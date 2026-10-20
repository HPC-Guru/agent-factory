"""The Factory ("Education") graph.

analyze_job → execute_research (parallel, one Send per task) → evaluate_coverage
  ↺ (loops back to execute_research for weak domains, capped) → build_knowledge_base
  → synthesize_persona → validate_persona → publish

State is plain JSON (dicts and lists) so checkpoints deserialize under strict msgpack rules.
Every node starts at a kill-switch gate: a paused agent interrupts within one graph step.
"""

from __future__ import annotations

import hashlib
import operator
import uuid
from collections import Counter, defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Annotated, Any, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Send, interrupt
from sqlalchemy import select

from agent_factory.audit import record_audit
from agent_factory.config import Settings
from agent_factory.db.models import Agent, AgentStatus, ResearchKind, ResearchRun, RunStatus, Source
from agent_factory.db.session import SessionFactory, transaction
from agent_factory.errors import AgentFactoryError, GapReason, ProviderError
from agent_factory.events import EventBus
from agent_factory.factory import prompts
from agent_factory.knowledge.store import KnowledgeStore
from agent_factory.logs import bind_context, get_logger
from agent_factory.notify import Notifier
from agent_factory.personas.service import (
    create_persona_version,
    current_guardrails,
    current_persona_content,
)
from agent_factory.providers.llm import generate_structured
from agent_factory.providers.registry import Providers
from agent_factory.research.tools import ResearchTool
from agent_factory.research.untrusted import wrap_untrusted
from agent_factory.schemas.events import EventType
from agent_factory.schemas.persona import (
    AvatarSpec,
    Citation,
    KnowledgeClaim,
    PersonaContent,
    QualityStandard,
    ResearchGap,
    SourceType,
)
from agent_factory.schemas.research import (
    BatchClaimSupport,
    DomainCoverage,
    DomainCoverageJudgement,
    Finding,
    LearningSummary,
    PersonaDraft,
    ResearchPlan,
    ResearchTask,
    SourceNotes,
    StudyDelta,
    domain_key,
)
from agent_factory.schemas.seed import Seed, seed_brief
from agent_factory.usage import UsageMeter

log = get_logger(__name__)

PublishedCallback = Callable[[uuid.UUID, int, ResearchKind], Awaitable[None]]


class FactoryState(TypedDict, total=False):
    agent_id: str
    research_run_id: str
    kind: str
    topic: str | None
    iteration: int
    plan: dict[str, Any]
    pending_tasks: list[dict[str, Any]]
    findings: Annotated[list[dict[str, Any]], operator.add]
    gaps: Annotated[list[dict[str, Any]], operator.add]
    attempted_queries: Annotated[list[str], operator.add]
    coverage: list[dict[str, Any]]
    citations: list[dict[str, Any]]
    new_citation_ids: list[str]
    persona: dict[str, Any]
    new_claim_ids: list[str]
    removed_claims: list[dict[str, Any]]
    learned_summary: str
    persona_changed: bool


class ResearchTaskState(TypedDict):
    agent_id: str
    research_run_id: str
    kind: str
    task: dict[str, Any]
    role_title: str
    domain_name: str
    domain_description: str


@dataclass
class FactoryDeps:
    settings: Settings
    providers: Providers
    sessions: SessionFactory
    knowledge: KnowledgeStore
    events: EventBus
    notifier: Notifier
    tools: dict[SourceType, ResearchTool]
    on_published: PublishedCallback


@dataclass
class _RunContext:
    meter: UsageMeter
    blocked_domains: tuple[str, ...] = ()
    known_urls: frozenset[str] = frozenset()
    source_types: tuple[SourceType, ...] = ()
    agent_name: str = ""
    job_description: str = ""
    avatar: dict[str, Any] = field(default_factory=dict)
    seed_brief: str = ""  # bring-your-own persona and skills, summarised for the planner
    seed_persona: str = ""  # bring-your-own persona text, for persona synthesis


def _now() -> datetime:
    return datetime.now(UTC)


def ready_for_duty_message(name: str) -> str:
    """'Agent {name} is ready for duty.' without doubling the default 'Agent X' naming."""
    label = name if name.lower().startswith("agent ") else f"Agent {name}"
    return f"{label} is ready for duty."


def _uuid(value: str) -> uuid.UUID:
    return uuid.UUID(value)


class FactoryGraph:
    def __init__(self, deps: FactoryDeps) -> None:
        self.deps = deps
        self._runs: dict[str, _RunContext] = {}

    # ── Graph assembly ───────────────────────────────────────────────────────

    def builder(self) -> StateGraph[FactoryState, None, FactoryState, FactoryState]:
        graph: StateGraph[FactoryState, None, FactoryState, FactoryState] = StateGraph(FactoryState)
        graph.add_node("analyze_job", self.analyze_job)
        graph.add_node("execute_research", self.execute_research)
        graph.add_node("evaluate_coverage", self.evaluate_coverage)
        graph.add_node("build_knowledge_base", self.build_knowledge_base)
        graph.add_node("synthesize_persona", self.synthesize_persona)
        graph.add_node("validate_persona", self.validate_persona)
        graph.add_node("publish", self.publish)
        graph.add_edge(START, "analyze_job")
        graph.add_conditional_edges(
            "analyze_job", self.route_research, ["execute_research", "build_knowledge_base"]
        )
        graph.add_edge("execute_research", "evaluate_coverage")
        graph.add_conditional_edges(
            "evaluate_coverage", self.route_research, ["execute_research", "build_knowledge_base"]
        )
        graph.add_edge("build_knowledge_base", "synthesize_persona")
        graph.add_edge("synthesize_persona", "validate_persona")
        graph.add_edge("validate_persona", "publish")
        graph.add_edge("publish", END)
        return graph

    def compile(
        self, checkpointer: BaseCheckpointSaver[Any]
    ) -> CompiledStateGraph[FactoryState, None, FactoryState, FactoryState]:
        return self.builder().compile(checkpointer=checkpointer)

    # ── Shared helpers ───────────────────────────────────────────────────────

    async def _context(self, state: FactoryState | ResearchTaskState) -> _RunContext:
        run_id = state["research_run_id"]
        context = self._runs.get(run_id)
        if context is not None:
            return context
        settings = self.deps.settings
        agent_id = _uuid(state["agent_id"])
        async with self.deps.sessions() as session:
            run = await session.get(ResearchRun, _uuid(run_id))
            agent = await session.get(Agent, agent_id)
            if run is None or agent is None:
                raise AgentFactoryError(f"research run {run_id} or its agent no longer exists")
            blocked: tuple[str, ...] = ()
            if agent.guardrails_version >= 1:
                blocked = tuple((await current_guardrails(session, agent)).blocked_domains)
            meter = UsageMeter(
                token_budget=settings.research_token_budget,
                cost_budget_usd=settings.research_cost_budget_usd,
                cost_input_per_mtok=settings.llm_cost_input_per_mtok,
                cost_output_per_mtok=settings.llm_cost_output_per_mtok,
            )
            meter.restore(dict(run.summary.get("usage", {})))
            context = _RunContext(
                meter=meter,
                blocked_domains=blocked,
                source_types=tuple(SourceType(t) for t in agent.source_types),
                agent_name=agent.name,
                job_description=agent.job_description,
                avatar=dict(agent.avatar),
            )
            if agent.seed:
                seed = Seed.model_validate(agent.seed)
                context.seed_brief = seed_brief(seed)
                context.seed_persona = seed.persona.text if seed.persona else ""
        if state["kind"] != ResearchKind.REFRESH.value:
            context.known_urls = await self.deps.knowledge.known_urls(agent_id)
        self._runs[run_id] = context
        return context

    async def _gate(self, state: FactoryState | ResearchTaskState) -> None:
        """Kill switch: interrupt if the agent was paused. Resumed via Command(resume=...)."""
        async with self.deps.sessions() as session:
            paused = await session.scalar(select(Agent.paused).where(Agent.id == _uuid(state["agent_id"])))
        if paused:
            interrupt({"reason": "paused", "agent_id": state["agent_id"]})

    async def _save_usage(self, run_id: str) -> None:
        context = self._runs.get(run_id)
        if context is None:
            return
        async with transaction(self.deps.sessions) as session:
            run = await session.get(ResearchRun, _uuid(run_id))
            if run is not None:
                run.tokens_used = context.meter.tokens
                run.cost_usd = context.meter.cost_usd
                run.summary = {**run.summary, "usage": context.meter.snapshot()}

    async def _emit(
        self, state: FactoryState | ResearchTaskState, event: EventType, payload: dict[str, Any]
    ) -> None:
        await self.deps.events.publish(
            event,
            agent_id=_uuid(state["agent_id"]),
            run_id=_uuid(state["research_run_id"]),
            payload=payload,
        )

    def finish_run(self, run_id: str) -> None:
        self._runs.pop(run_id, None)

    # ── Nodes ────────────────────────────────────────────────────────────────

    async def analyze_job(self, state: FactoryState) -> dict[str, Any]:
        await self._gate(state)
        bind_context(agent_id=state["agent_id"], run_id=state["research_run_id"])
        context = await self._context(state)
        settings = self.deps.settings
        kind = ResearchKind(state["kind"])
        llm = self.deps.providers.llm

        if kind is ResearchKind.INITIAL:
            plan = await generate_structured(
                llm,
                prompts.analyze_job(
                    job_description=context.job_description,
                    agent_name=context.agent_name,
                    max_domains=settings.research_max_domains,
                    queries_per_domain=settings.research_queries_per_domain,
                    owner_material=context.seed_brief,
                ),
                ResearchPlan,
                model=self.deps.providers.research_model,
                meter=context.meter,
                max_tokens=3000,
            )
        else:
            async with self.deps.sessions() as session:
                agent = await session.get(Agent, _uuid(state["agent_id"]))
                assert agent is not None
                stored_plan = ResearchPlan.model_validate(agent.research_plan)
            if kind is ResearchKind.STUDY and state.get("topic"):
                plan = await generate_structured(
                    llm,
                    prompts.analyze_topic(
                        topic=str(state["topic"]),
                        role_title=stored_plan.role_title,
                        role_summary=stored_plan.role_summary,
                        queries_per_domain=settings.research_queries_per_domain,
                    ),
                    ResearchPlan,
                    model=self.deps.providers.research_model,
                    meter=context.meter,
                    max_tokens=2000,
                )
                plan = plan.model_copy(
                    update={
                        "role_title": stored_plan.role_title,
                        "role_summary": stored_plan.role_summary,
                        "domains": plan.domains[:2],
                    }
                )
            else:
                plan = stored_plan

        plan = self._clip_plan(plan)
        tasks = self._initial_tasks(plan, context.source_types)
        await self._emit(
            state,
            EventType.RESEARCH_PLAN,
            {
                "role_title": plan.role_title,
                "domains": [
                    {"key": d.key, "name": d.name, "priority": d.priority, "queries": d.queries}
                    for d in plan.domains
                ],
                "competitors": plan.competitors,
                "task_count": len(tasks),
            },
        )
        await self._save_usage(state["research_run_id"])
        return {
            "plan": plan.model_dump(mode="json"),
            "iteration": 1,
            "pending_tasks": [t.model_dump(mode="json") for t in tasks],
            "coverage": [],
        }

    def _clip_plan(self, plan: ResearchPlan) -> ResearchPlan:
        settings = self.deps.settings
        seen: set[str] = set()
        domains = []
        for domain in sorted(plan.domains, key=lambda d: d.priority):
            if domain.key in seen:
                continue
            seen.add(domain.key)
            domains.append(
                domain.model_copy(update={"queries": domain.queries[: settings.research_queries_per_domain]})
            )
        return plan.model_copy(update={"domains": domains[: settings.research_max_domains]})

    def _initial_tasks(self, plan: ResearchPlan, source_types: tuple[SourceType, ...]) -> list[ResearchTask]:
        """Web for every query; docs for each domain; PDFs and video for essential domains."""
        enabled = set(source_types) or {SourceType.WEB}
        tasks: list[ResearchTask] = []
        for domain in plan.domains:
            first = domain.queries[0]
            if SourceType.WEB in enabled:
                tasks.extend(
                    ResearchTask(domain_key=domain.key, query=q, source_type=SourceType.WEB, iteration=1)
                    for q in domain.queries
                )
            if SourceType.DOCS in enabled:
                tasks.append(
                    ResearchTask(domain_key=domain.key, query=first, source_type=SourceType.DOCS, iteration=1)
                )
            if domain.priority == 1:
                for source_type in (SourceType.PDF, SourceType.YOUTUBE):
                    if source_type in enabled:
                        tasks.append(
                            ResearchTask(
                                domain_key=domain.key, query=first, source_type=source_type, iteration=1
                            )
                        )
        return tasks

    def route_research(self, state: FactoryState) -> list[Send] | str:
        pending = state.get("pending_tasks") or []
        if not pending:
            return "build_knowledge_base"
        plan = ResearchPlan.model_validate(state["plan"])
        domains = {d.key: d for d in plan.domains}
        sends = []
        for raw in pending:
            task = ResearchTask.model_validate(raw)
            domain = domains.get(task.domain_key)
            payload: ResearchTaskState = {
                "agent_id": state["agent_id"],
                "research_run_id": state["research_run_id"],
                "kind": state["kind"],
                "task": raw,
                "role_title": plan.role_title,
                "domain_name": domain.name if domain else task.domain_key,
                "domain_description": domain.description if domain else "",
            }
            sends.append(Send("execute_research", payload))
        return sends

    async def execute_research(self, state: ResearchTaskState) -> dict[str, Any]:
        await self._gate(state)
        context = await self._context(state)
        task = ResearchTask.model_validate(state["task"])
        settings = self.deps.settings
        tool = self.deps.tools.get(task.source_type)
        if tool is None:
            gap = ResearchGap(
                domain=task.domain_key,
                description=f"{task.source_type.value} research is disabled in this deployment",
                reason=GapReason.SOURCE_TYPE_DISABLED.value,
                source_type=task.source_type,
            )
            await self._emit(state, EventType.RESEARCH_GAP, gap.model_dump(mode="json"))
            return {"gaps": [gap.model_dump(mode="json")], "attempted_queries": [task.query]}

        outcome = await tool.run(
            task,
            max_results=settings.research_results_per_query,
            blocked_domains=context.blocked_domains,
            skip_urls=context.known_urls,
        )
        findings: list[dict[str, Any]] = []
        failure_reasons: Counter[str] = Counter()
        for failure in outcome.failures:
            failure_reasons[failure.reason.value] += 1
            if failure.url:
                await self._emit(
                    state,
                    EventType.RESEARCH_SKIPPED,
                    {
                        "url": failure.url,
                        "reason": failure.reason.value,
                        "detail": failure.detail[:300],
                        "domain": task.domain_key,
                        "source_type": task.source_type.value,
                    },
                )

        for source in outcome.sources:
            try:
                notes = await generate_structured(
                    self.deps.providers.llm,
                    prompts.source_notes(
                        role_title=state["role_title"],
                        domain_name=state["domain_name"],
                        domain_description=state["domain_description"],
                        query=task.query,
                        url=source.url,
                        title=source.title,
                        text=source.text,
                        max_chars=settings.research_max_source_chars,
                    ),
                    SourceNotes,
                    model=self.deps.providers.research_model,
                    meter=context.meter,
                    max_tokens=1500,
                )
            except ProviderError as exc:
                failure_reasons[GapReason.PROVIDER_FAILED.value] += 1
                log.warning("notes_failed", url=source.url, error=str(exc))
                continue
            if not notes.relevant or not (notes.summary or notes.key_points):
                continue
            finding = Finding(
                url=source.url,
                title=source.title[:500],
                source_type=source.source_type,
                domain_key=task.domain_key,
                query=task.query,
                retrieved_at=source.fetched_at,
                content_hash=hashlib.sha256(source.text.encode("utf-8")).hexdigest(),
                notes=notes,
            )
            findings.append(finding.model_dump(mode="json"))
            await self._emit(
                state,
                EventType.RESEARCH_SOURCE,
                {
                    "url": finding.url,
                    "title": finding.title,
                    "source_type": finding.source_type.value,
                    "domain": finding.domain_key,
                    "summary": notes.summary[:400],
                    "iteration": task.iteration,
                },
            )

        gaps: list[dict[str, Any]] = []
        if not findings:
            reason = failure_reasons.most_common(1)[0][0] if failure_reasons else GapReason.NO_RESULTS.value
            gap = ResearchGap(
                domain=task.domain_key,
                description=(
                    f"No usable {task.source_type.value} sources for “{task.query}”"
                    + (f" ({sum(failure_reasons.values())} skipped)" if failure_reasons else "")
                ),
                reason=reason,
                source_type=task.source_type,
            )
            gaps.append(gap.model_dump(mode="json"))
            await self._emit(state, EventType.RESEARCH_GAP, gap.model_dump(mode="json"))
        await self._save_usage(state["research_run_id"])
        return {"findings": findings, "gaps": gaps, "attempted_queries": [task.query]}

    async def evaluate_coverage(self, state: FactoryState) -> dict[str, Any]:
        await self._gate(state)
        context = await self._context(state)
        settings = self.deps.settings
        plan = ResearchPlan.model_validate(state["plan"])
        iteration = int(state.get("iteration", 1))
        findings = [Finding.model_validate(f) for f in state.get("findings", [])]
        by_domain: dict[str, list[Finding]] = defaultdict(list)
        for finding in findings:
            by_domain[finding.domain_key].append(finding)
        attempted = set(state.get("attempted_queries", []))

        coverage: list[DomainCoverage] = []
        follow_ups: list[ResearchTask] = []
        for domain in plan.domains:
            domain_findings = by_domain.get(domain.key, [])
            distinct = {f.url for f in domain_findings}
            if not domain_findings:
                judgement = DomainCoverageJudgement(
                    score=0.0, missing_topics=[domain.description], follow_up_queries=[]
                )
            else:
                digest = "\n\n".join(
                    f"[{f.title}] {f.notes.summary}\n" + "\n".join(f"- {p}" for p in f.notes.key_points[:5])
                    for f in domain_findings[:10]
                )
                judgement = await generate_structured(
                    self.deps.providers.llm,
                    prompts.coverage(
                        role_title=plan.role_title,
                        domain_name=domain.name,
                        domain_description=domain.description,
                        notes_digest=digest[:9000],
                    ),
                    DomainCoverageJudgement,
                    model=self.deps.providers.research_model,
                    meter=context.meter,
                    max_tokens=800,
                )
            count_cap = 1.0 if len(distinct) >= 2 else (0.6 if distinct else 0.0)
            score = round(min(judgement.score, count_cap), 2)
            coverage.append(
                DomainCoverage(
                    domain_key=domain.key,
                    name=domain.name,
                    score=score,
                    source_count=len(distinct),
                    missing_topics=judgement.missing_topics,
                    iteration=iteration,
                )
            )
            if score < settings.research_coverage_threshold:
                queries = [q for q in judgement.follow_up_queries if q not in attempted]
                if not domain_findings:
                    queries = queries or [f"{domain.name} {plan.role_title} guide"]
                for query in queries[:2]:
                    if query in attempted:
                        continue
                    follow_ups.append(
                        ResearchTask(
                            domain_key=domain.key,
                            query=query,
                            source_type=SourceType.WEB,
                            iteration=iteration + 1,
                        )
                    )

        await self._emit(
            state,
            EventType.RESEARCH_COVERAGE,
            {
                "iteration": iteration,
                "domains": [c.model_dump(mode="json") for c in coverage],
                "follow_up_queries": [t.query for t in follow_ups],
            },
        )
        await self._save_usage(state["research_run_id"])

        loop_again = bool(follow_ups) and iteration < settings.research_max_coverage_loops
        gaps: list[dict[str, Any]] = []
        if not loop_again:
            for item in coverage:
                if item.score < settings.research_coverage_threshold:
                    gap = ResearchGap(
                        domain=item.domain_key,
                        description=(
                            f"Coverage {int(item.score * 100)}% after {iteration} research "
                            f"iteration(s). Missing: {', '.join(item.missing_topics[:4]) or 'depth'}"
                        ),
                        reason=GapReason.LOW_COVERAGE.value,
                    )
                    gaps.append(gap.model_dump(mode="json"))
                    await self._emit(state, EventType.RESEARCH_GAP, gap.model_dump(mode="json"))
        return {
            "coverage": [c.model_dump(mode="json") for c in coverage],
            "pending_tasks": [t.model_dump(mode="json") for t in follow_ups] if loop_again else [],
            "iteration": iteration + 1 if loop_again else iteration,
            "gaps": gaps,
        }

    async def build_knowledge_base(self, state: FactoryState) -> dict[str, Any]:
        await self._gate(state)
        agent_id = _uuid(state["agent_id"])
        findings = [Finding.model_validate(f) for f in state.get("findings", [])]
        result = await self.deps.knowledge.add_findings(agent_id, _uuid(state["research_run_id"]), findings)
        kind = ResearchKind(state["kind"])

        existing: list[Citation] = []
        if kind is not ResearchKind.INITIAL:
            async with self.deps.sessions() as session:
                agent = await session.get(Agent, agent_id)
                assert agent is not None
                existing = (await current_persona_content(session, agent)).citations
        by_source = {c.source_id: c for c in existing}
        next_number = 1 + max((int(c.id[1:]) for c in existing if c.id[1:].isdigit()), default=0)
        citations = list(existing)
        new_ids: list[str] = []
        for stored in sorted(result.sources, key=lambda s: (s.domain_key, s.url)):
            if stored.id in by_source:
                old = by_source[stored.id]
                refreshed = old.model_copy(
                    update={"retrieved_at": stored.retrieved_at, "title": stored.title}
                )
                citations[citations.index(old)] = refreshed
                new_ids.append(old.id)
                continue
            citation = Citation(
                id=f"S{next_number}",
                source_id=stored.id,
                url=stored.url,
                title=stored.title,
                source_type=SourceType(stored.source_type),
                retrieved_at=stored.retrieved_at,
            )
            next_number += 1
            citations.append(citation)
            new_ids.append(citation.id)

        await self._emit(
            state,
            EventType.RESEARCH_KNOWLEDGE_BUILT,
            {
                "sources_stored": len(result.sources),
                "new_sources": sum(1 for s in result.sources if s.is_new),
                "chunks_added": result.chunks_added,
                "duplicates_merged": result.duplicate_findings,
            },
        )
        return {
            "citations": [c.model_dump(mode="json") for c in citations],
            "new_citation_ids": new_ids,
        }

    def _evidence_block(
        self, citations: list[Citation], notes_by_url: dict[str, SourceNotes], *, only: set[str] | None
    ) -> str:
        """Round-robin across domains so a context budget is spread evenly."""
        limit = self.deps.settings.synthesis_evidence_chars
        entries: list[str] = []
        for citation in citations:
            if only is not None and citation.id not in only:
                continue
            notes = notes_by_url.get(citation.url)
            if notes is None:
                continue
            body = notes.summary + "\n" + "\n".join(f"- {p}" for p in notes.key_points)
            entries.append(
                f"[{citation.id}] {citation.title} ({citation.url})\n"
                + wrap_untrusted(body, label=citation.id, max_chars=1500)
            )
        block, used = [], 0
        for entry in entries:
            if used + len(entry) > limit:
                break
            block.append(entry)
            used += len(entry)
        return "\n\n".join(block) if block else "(no evidence was gathered)"

    async def synthesize_persona(self, state: FactoryState) -> dict[str, Any]:
        await self._gate(state)
        context = await self._context(state)
        kind = ResearchKind(state["kind"])
        plan = ResearchPlan.model_validate(state["plan"])
        citations = [Citation.model_validate(c) for c in state.get("citations", [])]
        valid_ids = {c.id for c in citations}
        findings = [Finding.model_validate(f) for f in state.get("findings", [])]
        notes_by_url = {f.url: f.notes for f in findings}
        gaps = [ResearchGap.model_validate(g) for g in state.get("gaps", [])]
        removed: list[dict[str, Any]] = []

        def cited(ids: list[str]) -> list[str]:
            return [i for i in dict.fromkeys(ids) if i in valid_ids]

        if kind is ResearchKind.INITIAL:
            evidence = self._evidence_block(citations, notes_by_url, only=None)
            draft = await generate_structured(
                self.deps.providers.llm,
                prompts.synthesize_persona(
                    plan=plan,
                    job_description=context.job_description,
                    agent_name=context.agent_name,
                    evidence=evidence,
                    owner_persona=context.seed_persona,
                ),
                PersonaDraft,
                model=self.deps.providers.research_model,
                meter=context.meter,
                max_tokens=6000,
            )
            claims: list[KnowledgeClaim] = []
            for draft_claim in draft.knowledge_summary:
                ids = cited(draft_claim.citation_ids)
                if not ids:
                    removed.append({"statement": draft_claim.statement, "reason": "no valid citation"})
                    continue
                claims.append(
                    KnowledgeClaim(
                        id=f"K{len(claims) + 1}",
                        domain=domain_key(draft_claim.domain),
                        statement=draft_claim.statement[:600],
                        citation_ids=ids,
                    )
                )
            content = PersonaContent(
                name=context.agent_name,
                avatar=AvatarSpec.model_validate(context.avatar),
                role_summary=draft.role_summary,
                system_prompt=draft.system_prompt,
                tone=draft.tone[:500],
                capabilities=draft.capabilities,
                out_of_scope=draft.out_of_scope,
                quality_standards=[
                    QualityStandard(statement=s.statement[:400], citation_ids=cited(s.citation_ids))
                    for s in draft.quality_standards
                ],
                knowledge_summary=claims,
                citations=citations,
                research_gaps=gaps,
            )
            new_claim_ids = [c.id for c in claims]
            summary = draft.role_summary
        else:
            async with self.deps.sessions() as session:
                agent = await session.get(Agent, _uuid(state["agent_id"]))
                assert agent is not None
                current = await current_persona_content(session, agent)
            new_ids = set(state.get("new_citation_ids", []))
            new_claim_ids = []
            if not new_ids:
                await self._emit(state, EventType.PERSONA_SYNTHESIZED, {"changed": False})
                return {
                    "persona": current.model_dump(mode="json"),
                    "new_claim_ids": [],
                    "removed_claims": [],
                    "learned_summary": "No new public sources were found for this study session.",
                    "persona_changed": False,
                }
            evidence = self._evidence_block(citations, notes_by_url, only=new_ids)
            delta = await generate_structured(
                self.deps.providers.llm,
                prompts.study_delta(
                    agent_name=current.name,
                    role_summary=current.role_summary,
                    topic=state.get("topic"),
                    known_claims=[c.statement for c in current.knowledge_summary],
                    evidence=evidence,
                ),
                StudyDelta,
                model=self.deps.providers.research_model,
                meter=context.meter,
                max_tokens=4000,
            )
            next_number = 1 + max(
                (int(c.id[1:]) for c in current.knowledge_summary if c.id[1:].isdigit()), default=0
            )
            claims = list(current.knowledge_summary)
            for draft_claim in delta.new_knowledge:
                ids = [i for i in cited(draft_claim.citation_ids) if i in new_ids]
                if not ids:
                    removed.append({"statement": draft_claim.statement, "reason": "no valid citation"})
                    continue
                claim = KnowledgeClaim(
                    id=f"K{next_number}",
                    domain=domain_key(draft_claim.domain),
                    statement=draft_claim.statement[:600],
                    citation_ids=ids,
                )
                next_number += 1
                claims.append(claim)
                new_claim_ids.append(claim.id)
            capabilities = list(dict.fromkeys([*current.capabilities, *delta.new_capabilities]))
            standards = list(current.quality_standards) + [
                QualityStandard(statement=s.statement[:400], citation_ids=cited(s.citation_ids))
                for s in delta.new_quality_standards
            ]
            content = current.model_copy(
                update={
                    "capabilities": capabilities,
                    "quality_standards": standards,
                    "knowledge_summary": claims,
                    "citations": citations,
                    "research_gaps": [*current.research_gaps, *gaps][-60:],
                }
            )
            summary = delta.learned_summary

        await self._emit(
            state,
            EventType.PERSONA_SYNTHESIZED,
            {
                "changed": True,
                "claims": len(content.knowledge_summary),
                "new_claims": len(new_claim_ids),
                "capabilities": len(content.capabilities),
            },
        )
        await self._save_usage(state["research_run_id"])
        return {
            "persona": content.model_dump(mode="json"),
            "new_claim_ids": new_claim_ids,
            "removed_claims": removed,
            "learned_summary": summary,
            "persona_changed": True,
        }

    async def _citation_evidence(
        self, citation_ids: set[str], citations: dict[str, Citation], notes_by_url: dict[str, SourceNotes]
    ) -> str:
        blocks = []
        missing_urls = []
        for cid in sorted(citation_ids):
            citation = citations.get(cid)
            if citation is None:
                continue
            notes = notes_by_url.get(citation.url)
            if notes is None:
                missing_urls.append(cid)
                continue
            body = notes.summary + "\n" + "\n".join(f"- {p}" for p in notes.key_points)
            body += "\n" + "\n".join(f'Quote: "{q}"' for q in notes.excerpts)
            blocks.append(f"[{cid}] {citation.title}\n" + wrap_untrusted(body, label=cid, max_chars=2000))
        if missing_urls:
            ids = [citations[cid].source_id for cid in missing_urls]
            async with self.deps.sessions() as session:
                rows = (await session.scalars(select(Source).where(Source.id.in_(ids)))).all()
            by_id = {row.id: row for row in rows}
            for cid in missing_urls:
                source = by_id.get(citations[cid].source_id)
                if source is None:
                    continue
                body = source.summary + "\n" + "\n".join(f'Quote: "{q}"' for q in source.excerpts)
                blocks.append(f"[{cid}] {source.title}\n" + wrap_untrusted(body, label=cid, max_chars=2000))
        return "\n\n".join(blocks)

    async def validate_persona(self, state: FactoryState) -> dict[str, Any]:
        await self._gate(state)
        context = await self._context(state)
        if not state.get("persona_changed", True):
            return {}
        content = PersonaContent.model_validate(state["persona"])
        citations = {c.id: c for c in content.citations}
        findings = [Finding.model_validate(f) for f in state.get("findings", [])]
        notes_by_url = {f.url: f.notes for f in findings}
        to_check = set(state.get("new_claim_ids", []))
        removed = list(state.get("removed_claims", []))
        gaps = list(content.research_gaps)

        kept: list[KnowledgeClaim] = []
        pending = [c for c in content.knowledge_summary if c.id in to_check]
        verdicts: dict[str, bool] = {}
        batch_size = 5
        for start in range(0, len(pending), batch_size):
            batch = pending[start : start + batch_size]
            evidence = await self._citation_evidence(
                {cid for claim in batch for cid in claim.citation_ids}, citations, notes_by_url
            )
            judgement = await generate_structured(
                self.deps.providers.llm,
                prompts.claim_support(claims=[c.statement for c in batch], evidence=evidence),
                BatchClaimSupport,
                model=self.deps.providers.verifier_model,
                meter=context.meter,
                max_tokens=1500,
            )
            results = {item.index: item.supported for item in judgement.results}
            for index, claim in enumerate(batch):
                # A claim the checker skipped is treated as unsupported: never silently kept.
                verdicts[claim.id] = results.get(index, False)

        for claim in content.knowledge_summary:
            if claim.id in to_check and not verdicts.get(claim.id, False):
                removed.append({"statement": claim.statement, "reason": "not supported by cited sources"})
                gaps.append(
                    ResearchGap(
                        domain=claim.domain,
                        description=f"Removed unsupported claim: {claim.statement[:240]}",
                        reason=GapReason.UNSUPPORTED_CLAIM.value,
                    )
                )
                continue
            kept.append(claim)

        validated = content.model_copy(update={"knowledge_summary": kept, "research_gaps": gaps[-80:]})
        await self._emit(
            state,
            EventType.PERSONA_VALIDATED,
            {
                "checked": len(pending),
                "kept": len([c for c in kept if c.id in to_check]),
                "removed": len(removed),
                "removed_claims": removed[:20],
            },
        )
        await self._save_usage(state["research_run_id"])
        return {"persona": validated.model_dump(mode="json"), "removed_claims": removed}

    async def publish(self, state: FactoryState) -> dict[str, Any]:
        await self._gate(state)
        context = await self._context(state)
        agent_id = _uuid(state["agent_id"])
        run_id = _uuid(state["research_run_id"])
        kind = ResearchKind(state["kind"])
        content = PersonaContent.model_validate(state["persona"])
        changed = bool(state.get("persona_changed", True))
        new_claim_ids = set(state.get("new_claim_ids", []))
        citations = {c.id: c for c in content.citations}
        new_citation_ids = set(state.get("new_citation_ids", []))

        async with transaction(self.deps.sessions) as session:
            agent = await session.scalar(select(Agent).where(Agent.id == agent_id).with_for_update())
            assert agent is not None
            version = agent.persona_version
            if changed:
                if kind is ResearchKind.INITIAL:
                    note = "Initial education"
                elif kind is ResearchKind.STUDY:
                    note = f"Studied: {state.get('topic') or 'topic'}"
                else:
                    note = "Full knowledge refresh"
                version = await create_persona_version(
                    session, agent, content, author="factory", change_note=note
                )
            if kind is ResearchKind.INITIAL:
                agent.research_plan = state["plan"]
            target_status = AgentStatus.READY.value
            if agent.paused:
                agent.status_before_pause = target_status
            else:
                agent.status = target_status
            summary = LearningSummary(
                topic=state.get("topic"),
                new_sources=len(new_citation_ids),
                new_claims=[c.statement for c in content.knowledge_summary if c.id in new_claim_ids][:15],
                sources=[
                    {"id": cid, "title": citations[cid].title, "url": citations[cid].url}
                    for cid in sorted(new_citation_ids, key=lambda x: int(x[1:]) if x[1:].isdigit() else 0)
                    if cid in citations
                ][:20],
                gaps=[g["description"] for g in state.get("gaps", [])][:10],
                persona_version=version,
            )
            run = await session.get(ResearchRun, run_id)
            assert run is not None
            run.status = RunStatus.COMPLETED.value
            run.finished_at = _now()
            run.coverage = list(state.get("coverage", []))
            run.gaps = list(state.get("gaps", []))
            run.tokens_used = context.meter.tokens
            run.cost_usd = context.meter.cost_usd
            run.summary = {
                **run.summary,
                "usage": context.meter.snapshot(),
                "learning": summary.model_dump(mode="json"),
                "learned_summary": state.get("learned_summary", ""),
                "removed_claims": state.get("removed_claims", []),
            }
            record_audit(
                session,
                actor="factory",
                action=f"research.{kind.value}.completed",
                agent_id=agent_id,
                target=f"run {run_id}",
                details={"persona_version": version, "new_sources": len(new_citation_ids)},
            )
            agent_name = agent.name

        if kind is ResearchKind.INITIAL:
            message = ready_for_duty_message(agent_name)
            await self._emit(
                state,
                EventType.AGENT_READY,
                {
                    "message": message,
                    "persona_version": version,
                    "claims": len(content.knowledge_summary),
                    "sources": len(content.citations),
                    "gaps": len(content.research_gaps),
                    "coverage": state.get("coverage", []),
                },
            )
            await self.deps.notifier.notify(agent_id, f"✅ {message}")
        else:
            await self._emit(
                state,
                EventType.STUDY_COMPLETED,
                {
                    "message": state.get("learned_summary", ""),
                    "learning": summary.model_dump(mode="json"),
                    "persona_changed": changed,
                },
            )
            lines = [
                f"📚 {agent_name} finished studying"
                + (f" “{state.get('topic')}”" if state.get("topic") else "")
                + "."
            ]
            if state.get("learned_summary"):
                lines.append(str(state["learned_summary"]))
            for source in summary.sources[:5]:
                lines.append(f"• {source['title']} — {source['url']}")
            if changed:
                lines.append(f"Persona updated to v{version}.")
            await self.deps.notifier.notify(agent_id, "\n".join(lines))
        await self.deps.events.publish(
            EventType.AGENT_STATUS,
            agent_id=agent_id,
            payload={"status": AgentStatus.READY.value, "persona_version": version},
        )
        await self.deps.on_published(agent_id, version, kind)
        self.finish_run(state["research_run_id"])
        return {}
