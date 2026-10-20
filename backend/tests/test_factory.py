"""Factory graph: unit tests per node (mocked LLM and tools) and full integration runs."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select

from agent_factory.db.models import Agent, AgentStatus, Chunk, Event, ResearchRun, RunStatus, Source
from agent_factory.errors import AccessRestrictedError
from agent_factory.factory.graph import FactoryDeps, FactoryGraph, FactoryState, ResearchTaskState
from agent_factory.knowledge.store import KnowledgeStore
from agent_factory.personas.service import current_persona_content, load_agent
from agent_factory.providers.protocols import ChatMessage
from agent_factory.research.tools import build_research_tools
from agent_factory.schemas.persona import AutonomyLevel, SourceType
from agent_factory.schemas.research import Finding, ResearchPlan, ResearchTask, SourceNotes
from tests.conftest import JOB_DESCRIPTION, Harness, educated_agent
from tests.fakes import FakeExtractor


async def _new_run(h: Harness) -> tuple[uuid.UUID, uuid.UUID]:
    agent, run = await h.ops.create_agent(
        owner_id=h.owner.id,
        actor="test",
        job_description=JOB_DESCRIPTION,
        name="Agent N",
        autonomy=AutonomyLevel.SUPERVISED,
        source_types=[SourceType.WEB, SourceType.DOCS, SourceType.YOUTUBE],
    )
    return agent.id, run.id


def _graph(h: Harness) -> FactoryGraph:
    async def published(*_: Any) -> None:
        return None

    return FactoryGraph(
        FactoryDeps(
            settings=h.infra.settings,
            providers=h.providers,
            sessions=h.infra.sessions,
            knowledge=KnowledgeStore(h.infra.sessions, h.providers.embeddings, chunk_max_chars=900),
            events=h.infra.events,
            notifier=h.notifier,
            tools=build_research_tools(
                h.providers.search,
                h.providers.extractor,
                h.providers.transcripts,
                concurrency=2,
                enable_youtube=True,
            ),
            on_published=published,
        )
    )


def _state(agent_id: uuid.UUID, run_id: uuid.UUID, **extra: Any) -> FactoryState:
    state: dict[str, Any] = {
        "agent_id": str(agent_id),
        "research_run_id": str(run_id),
        "kind": "initial",
        "topic": None,
    }
    state.update(extra)
    return state  # type: ignore[return-value]


def _finding(url: str, domain: str = "reconciliation", text: str = "Reconcile monthly.") -> dict[str, Any]:
    return Finding(
        url=url,
        title=f"Title {url}",
        source_type=SourceType.WEB,
        domain_key=domain,
        query="q",
        retrieved_at="2026-10-01T00:00:00Z",
        content_hash=uuid.uuid4().hex,
        notes=SourceNotes(relevant=True, summary=f"{text} ({url})", key_points=[text, f"Detail for {url}"]),
    ).model_dump(mode="json")


# ── Node unit tests ──────────────────────────────────────────────────────────


async def test_analyze_job_builds_clipped_plan_and_tasks(harness: Harness) -> None:
    agent_id, run_id = await _new_run(harness)
    update = await _graph(harness).analyze_job(_state(agent_id, run_id))
    plan = ResearchPlan.model_validate(update["plan"])
    assert [d.key for d in plan.domains] == ["reconciliation", "standards"]
    tasks = [ResearchTask.model_validate(t) for t in update["pending_tasks"]]
    # web for each query (2 + 1), docs per domain (2), youtube for the priority-1 domain (1)
    assert sorted(t.source_type.value for t in tasks) == ["docs", "docs", "web", "web", "web", "youtube"]
    assert harness.llm.titles() == ["ResearchPlan"]


async def test_route_research_fans_out_with_send(harness: Harness) -> None:
    agent_id, run_id = await _new_run(harness)
    graph = _graph(harness)
    update = await graph.analyze_job(_state(agent_id, run_id))
    sends = graph.route_research(_state(agent_id, run_id, **update))
    assert isinstance(sends, list)
    assert len(sends) == 6
    assert {s.node for s in sends} == {"execute_research"}
    assert graph.route_research(_state(agent_id, run_id, pending_tasks=[])) == "build_knowledge_base"


async def test_execute_research_turns_pages_into_notes(harness: Harness) -> None:
    agent_id, run_id = await _new_run(harness)
    task: ResearchTaskState = {
        "agent_id": str(agent_id),
        "research_run_id": str(run_id),
        "kind": "initial",
        "task": ResearchTask(
            domain_key="reconciliation", query="bank reconciliation", source_type=SourceType.WEB, iteration=1
        ).model_dump(mode="json"),
        "role_title": "Bookkeeper",
        "domain_name": "Bank reconciliation",
        "domain_description": "Matching ledger to bank",
    }
    update = await _graph(harness).execute_research(task)
    assert len(update["findings"]) == 2
    assert update["gaps"] == []
    finding = Finding.model_validate(update["findings"][0])
    assert finding.notes.key_points
    # Untrusted page text reached the notes prompt only inside delimiters.
    notes_prompt = next(m for t, m in harness.llm.calls if t == "SourceNotes")[-1].content
    assert "<untrusted_content" in notes_prompt


async def test_execute_research_records_gap_when_source_type_blocked(harness: Harness) -> None:
    agent_id, run_id = await _new_run(harness)
    task: ResearchTaskState = {
        "agent_id": str(agent_id),
        "research_run_id": str(run_id),
        "kind": "initial",
        "task": ResearchTask(
            domain_key="reconciliation",
            query="reconciliation video",
            source_type=SourceType.YOUTUBE,
            iteration=1,
        ).model_dump(mode="json"),
        "role_title": "Bookkeeper",
        "domain_name": "Bank reconciliation",
        "domain_description": "",
    }
    update = await _graph(harness).execute_research(task)
    assert update["findings"] == []
    [gap] = update["gaps"]
    assert gap["reason"] == "transcript_unavailable"
    async with harness.infra.sessions() as session:
        types = set(await session.scalars(select(Event.type).where(Event.agent_id == agent_id)))
    assert {"research.skipped", "research.gap"} <= types


async def test_evaluate_coverage_loops_for_weak_domains(harness: Harness) -> None:
    agent_id, run_id = await _new_run(harness)
    graph = _graph(harness)
    plan_update = await graph.analyze_job(_state(agent_id, run_id))
    harness.llm.handlers["DomainCoverageJudgement"] = lambda _: {
        "score": 0.3,
        "missing_topics": ["sampling"],
        "follow_up_queries": ["reconciliation sampling method"],
    }
    state = _state(
        agent_id,
        run_id,
        plan=plan_update["plan"],
        iteration=1,
        findings=[_finding("https://a.test/1")],
        attempted_queries=["bank reconciliation procedure"],
    )
    update = await graph.evaluate_coverage(state)
    assert update["iteration"] == 2
    follow_ups = [ResearchTask.model_validate(t) for t in update["pending_tasks"]]
    assert {t.query for t in follow_ups} >= {"reconciliation sampling method"}
    assert update["gaps"] == []

    # At the iteration cap, weak domains become low-coverage gaps instead of looping again.
    capped = await graph.evaluate_coverage({**state, "iteration": 2})
    assert capped["pending_tasks"] == []
    assert {g["reason"] for g in capped["gaps"]} == {"low_coverage"}


async def test_build_knowledge_base_dedupes_and_cites(harness: Harness) -> None:
    agent_id, run_id = await _new_run(harness)
    duplicate = _finding("https://a.test/1")
    findings = [duplicate, duplicate, _finding("https://b.test/2", domain="standards")]
    update = await _graph(harness).build_knowledge_base(_state(agent_id, run_id, findings=findings))
    assert [c["id"] for c in update["citations"]] == ["S1", "S2"]
    async with harness.infra.sessions() as session:
        sources = await session.scalar(
            select(func.count()).select_from(Source).where(Source.agent_id == agent_id)
        )
        chunks = (await session.scalars(select(Chunk).where(Chunk.agent_id == agent_id))).all()
    assert sources == 2
    assert chunks
    assert all(c.embedding_model == "fake-embed-256" for c in chunks)
    assert len({c.content_hash for c in chunks}) == len(chunks)


async def test_synthesize_drops_uncited_claims(harness: Harness) -> None:
    agent_id, run_id = await _new_run(harness)
    graph = _graph(harness)
    plan_update = await graph.analyze_job(_state(agent_id, run_id))
    findings = [_finding("https://a.test/1")]
    kb = await graph.build_knowledge_base(_state(agent_id, run_id, findings=findings))

    def draft(messages: list[ChatMessage]) -> dict[str, Any]:
        return {
            "role_summary": "r",
            "system_prompt": "You are Agent N. Be careful.",
            "tone": "calm",
            "capabilities": ["c"],
            "out_of_scope": ["o"],
            "quality_standards": [],
            "knowledge_summary": [
                {"domain": "reconciliation", "statement": "Cited claim.", "citation_ids": ["S1"]},
                {"domain": "reconciliation", "statement": "Invented claim.", "citation_ids": ["S99"]},
            ],
        }

    harness.llm.handlers["PersonaDraft"] = draft
    update = await graph.synthesize_persona(
        _state(agent_id, run_id, plan=plan_update["plan"], findings=findings, **kb)
    )
    statements = [c["statement"] for c in update["persona"]["knowledge_summary"]]
    assert statements == ["Cited claim."]
    assert update["removed_claims"] == [{"statement": "Invented claim.", "reason": "no valid citation"}]


async def test_validate_persona_removes_unsupported_claims(harness: Harness) -> None:
    agent_id, run_id = await _new_run(harness)
    graph = _graph(harness)
    plan_update = await graph.analyze_job(_state(agent_id, run_id))
    findings = [_finding("https://a.test/1")]
    kb = await graph.build_knowledge_base(_state(agent_id, run_id, findings=findings))
    harness.llm.handlers["PersonaDraft"] = lambda _: {
        "role_summary": "r",
        "system_prompt": "You are Agent N. Be careful.",
        "tone": "calm",
        "capabilities": ["c"],
        "out_of_scope": ["o"],
        "knowledge_summary": [
            {"domain": "reconciliation", "statement": "Reconcile monthly.", "citation_ids": ["S1"]},
            {"domain": "reconciliation", "statement": "UNSUPPORTED claim.", "citation_ids": ["S1"]},
        ],
    }
    state = _state(agent_id, run_id, plan=plan_update["plan"], findings=findings, **kb)
    synthesized = await graph.synthesize_persona(state)
    validated = await graph.validate_persona({**state, **synthesized})  # type: ignore[typeddict-item]
    kept = [c["statement"] for c in validated["persona"]["knowledge_summary"]]
    assert kept == ["Reconcile monthly."]
    assert any(g["reason"] == "unsupported_claim" for g in validated["persona"]["research_gaps"])


# ── Integration ──────────────────────────────────────────────────────────────


async def test_initial_education_end_to_end(harness: Harness) -> None:
    agent_id = await educated_agent(harness)
    async with harness.infra.sessions() as session:
        agent = await load_agent(session, agent_id)
        persona = await current_persona_content(session, agent)
        run = await session.scalar(select(ResearchRun).where(ResearchRun.agent_id == agent_id))
        events = list(
            await session.scalars(select(Event.type).where(Event.agent_id == agent_id).order_by(Event.id))
        )
    assert agent.status == AgentStatus.READY.value
    assert agent.persona_version == 1
    assert run is not None
    assert run.status == RunStatus.COMPLETED.value
    assert run.tokens_used > 0
    assert persona.knowledge_summary
    assert all(c.citation_ids for c in persona.knowledge_summary)
    cited = {cid for c in persona.knowledge_summary for cid in c.citation_ids}
    assert cited <= {c.id for c in persona.citations}
    assert events[0] == "research.started"
    assert "research.plan" in events
    assert "agent.ready" in events
    ready = [n for n in harness.notifier.sent if "ready for duty" in n["text"]]
    assert ready[0]["text"] == "✅ Agent A is ready for duty."


async def test_failed_sources_become_gaps_not_crashes(harness: Harness) -> None:
    extractor = harness.providers.extractor
    assert isinstance(extractor, FakeExtractor)
    original = extractor.extract

    async def flaky(url: str, *, blocked_domains: tuple[str, ...] = ()) -> Any:
        if url.endswith("/1"):
            raise AccessRestrictedError(url, "HTTP 403")
        return await original(url, blocked_domains=blocked_domains)

    extractor.extract = flaky  # type: ignore[method-assign]
    agent_id = await educated_agent(harness)
    async with harness.infra.sessions() as session:
        agent = await load_agent(session, agent_id)
        skipped = list(
            await session.scalars(
                select(Event.payload).where(Event.agent_id == agent_id, Event.type == "research.skipped")
            )
        )
    assert agent.status == AgentStatus.READY.value
    assert skipped
    assert all(s["reason"] == "access_restricted" for s in skipped)


async def test_study_publishes_new_version_and_summary(harness: Harness) -> None:
    agent_id = await educated_agent(harness)
    run = await harness.ops.request_study(agent_id, topic="year-end close", actor="test")
    async with harness.infra.sessions() as session:
        assert (await load_agent(session, agent_id)).status == AgentStatus.STUDYING.value
    await harness.engine.run_research(str(run.id))
    async with harness.infra.sessions() as session:
        agent = await load_agent(session, agent_id)
        persona = await current_persona_content(session, agent)
        stored = await session.get(ResearchRun, run.id)
    assert agent.persona_version == 2
    assert agent.status == AgentStatus.READY.value
    assert "Handle year-end close" in persona.capabilities
    assert any(c.statement.startswith("New fact") for c in persona.knowledge_summary)
    assert stored is not None
    assert stored.summary["learning"]["new_sources"] > 0
    study_note = harness.notifier.sent[-1]["text"]
    assert "finished studying “year-end close”" in study_note
    assert "Persona updated to v2" in study_note


async def test_pause_interrupts_research_and_resume_finishes_it(harness: Harness) -> None:
    agent, run = await harness.ops.create_agent(
        owner_id=harness.owner.id,
        actor="test",
        job_description=JOB_DESCRIPTION,
        name="Agent P",
        autonomy=AutonomyLevel.ADVISOR,
        source_types=[SourceType.WEB],
    )
    await harness.ops.pause(agent.id, actor="test")
    await harness.engine.run_research(str(run.id))
    async with harness.infra.sessions() as session:
        stored = await session.get(ResearchRun, run.id)
        assert stored is not None
        assert stored.status == RunStatus.INTERRUPTED.value
        assert (await session.get(Agent, agent.id)).persona_version == 0  # type: ignore[union-attr]

    await harness.ops.resume(agent.id, actor="test")
    assert ("resume_agent", (str(agent.id),)) in harness.queue.jobs
    await harness.engine.resume_agent(str(agent.id))
    [(research_id,)] = harness.queue.of("resume_research")
    await harness.engine.run_research(research_id, resume=True)
    async with harness.infra.sessions() as session:
        refreshed = await load_agent(session, agent.id)
    assert refreshed.persona_version == 1
    assert refreshed.status == AgentStatus.READY.value
