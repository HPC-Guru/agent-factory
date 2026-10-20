"""Runtime graph: node unit tests, integration, approvals, restart durability, budgets, Study."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from sqlalchemy import select

from agent_factory.db.models import (
    Agent,
    AgentStatus,
    Approval,
    ApprovalStatus,
    AuditLog,
    Message,
    RunStatus,
    TaskRun,
)
from agent_factory.db.session import transaction
from agent_factory.errors import BudgetExceededError
from agent_factory.infra import create_infrastructure
from agent_factory.knowledge.store import KnowledgeStore
from agent_factory.personas.service import create_guardrails_version, current_guardrails, load_agent
from agent_factory.providers.protocols import ChatMessage, LLMUsage
from agent_factory.runtime.graph import RuntimeDeps, RuntimeGraph, RuntimeState
from agent_factory.schemas.runtime import VerificationReport
from tests.conftest import Harness, build_engine, educated_agent


async def _set_guardrails(h: Harness, agent_id: uuid.UUID, **changes: Any) -> None:
    async with transaction(h.infra.sessions) as session:
        agent = await load_agent(session, agent_id, for_update=True)
        current = await current_guardrails(session, agent)
        await create_guardrails_version(
            session, agent, current.model_copy(update=changes), author="test", change_note="test"
        )


async def _task(h: Harness, agent_id: uuid.UUID, text: str = "How often should we reconcile?") -> uuid.UUID:
    sent = await h.ops.send_message(agent_id, text, actor="test")
    return sent.task_run_id


async def _run(h: Harness, task_id: uuid.UUID) -> TaskRun:
    await h.engine.run_task(str(task_id))
    async with h.infra.sessions() as session:
        run = await session.get(TaskRun, task_id)
        assert run is not None
        return run


def _graph(h: Harness) -> RuntimeGraph:
    return RuntimeGraph(
        RuntimeDeps(
            settings=h.infra.settings,
            providers=h.providers,
            sessions=h.infra.sessions,
            knowledge=KnowledgeStore(h.infra.sessions, h.providers.embeddings, chunk_max_chars=900),
            events=h.infra.events,
            notifier=h.notifier,
        )
    )


async def _base_state(h: Harness, agent_id: uuid.UUID, text: str = "How often to reconcile?") -> RuntimeState:
    sent = await h.ops.send_message(agent_id, text, actor="test")
    state: RuntimeState = {
        "agent_id": str(agent_id),
        "task_run_id": str(sent.task_run_id),
        "conversation_id": str(sent.conversation_id),
        "user_input": text,
    }
    loaded = await _graph(h).load_agent(state)
    return {**state, **loaded}  # type: ignore[typeddict-item]


# ── Node unit tests ──────────────────────────────────────────────────────────


async def test_load_agent_and_plan_task(harness: Harness) -> None:
    agent_id = await educated_agent(harness)
    state = await _base_state(harness, agent_id)
    assert state["persona_version"] == 1
    assert state["guardrails"]["autonomy_level"] == "supervised"
    update = await _graph(harness).plan_task(state)
    assert update["plan"]["in_scope"] is True
    assert update["usage"]["input_tokens"] > 0


async def test_act_grounds_in_knowledge_first_and_drafts(harness: Harness) -> None:
    agent_id = await educated_agent(harness)
    state = await _base_state(harness, agent_id)
    graph = _graph(harness)
    state = {**state, **(await graph.plan_task(state))}  # type: ignore[typeddict-item]
    decisions: Iterator[dict[str, Any]] = iter(
        [
            {"tool_calls": [{"tool": "web_search", "args": {"query": "reconciliation frequency"}}]},
            {"ready_to_answer": True},
        ]
    )
    harness.llm.handlers["ActDecision"] = lambda _: next(decisions)
    update = await graph.act(state)
    assert update["tool_log"][0].startswith("knowledge_search")
    assert any(entry.startswith("web_search") for entry in update["tool_log"])
    assert {e["origin"] for e in update["evidence"]} == {"knowledge", "web"}
    assert "[E1]" in update["draft"]
    async with harness.infra.sessions() as session:
        audited = list(await session.scalars(select(AuditLog.target).where(AuditLog.action == "tool.call")))
    assert {"knowledge_search", "web_search"} <= set(audited)


async def test_act_refuses_tools_outside_allowlist(harness: Harness) -> None:
    agent_id = await educated_agent(harness)
    await _set_guardrails(harness, agent_id, tool_allowlist=["knowledge_search"])
    state = await _base_state(harness, agent_id)
    graph = _graph(harness)
    state = {**state, **(await graph.plan_task(state))}  # type: ignore[typeddict-item]
    decisions: Iterator[dict[str, Any]] = iter(
        [{"tool_calls": [{"tool": "web_search", "args": {"query": "x"}}]}, {"ready_to_answer": True}]
    )
    harness.llm.handlers["ActDecision"] = lambda _: next(decisions)
    update = await graph.act(state)
    assert "web_search skipped: not an allowed read-only tool" in update["tool_log"]


async def test_verify_labels_claims_with_kb_then_web(harness: Harness) -> None:
    agent_id = await educated_agent(harness)
    state = await _base_state(harness, agent_id)
    graph = _graph(harness)
    state = {**state, **(await graph.plan_task(state))}  # type: ignore[typeddict-item]
    state = {**state, **(await graph.act(state))}  # type: ignore[typeddict-item]
    harness.llm.handlers["ExtractedClaims"] = lambda _: {
        "claims": [
            "Reconcile bank accounts monthly.",
            "The moon is made of cheese.",
            "Reconcile yearly only.",
        ]
    }

    def judge(messages: list[ChatMessage]) -> dict[str, Any]:
        claim = messages[-1].content.split("\n", 1)[0]
        if "moon" in claim:
            return {"label": "unverifiable", "rationale": "nothing relevant", "evidence_ids": []}
        if "yearly" in claim:
            return {"label": "contradicted", "rationale": "sources say monthly", "evidence_ids": ["E1"]}
        return {"label": "supported", "rationale": "stated", "evidence_ids": ["E1"]}

    harness.llm.handlers["ClaimJudgement"] = judge
    update = await graph.verify(state)
    report = VerificationReport.model_validate(update["verification"])
    assert (report.supported, report.contradicted, report.unverifiable) == (1, 1, 1)
    assert report.status == "partially_verified"
    # The unverifiable claim triggered a live web lookup after the knowledge base came up short.
    assert any("moon" in q for q in harness.providers.search.queries)  # type: ignore[attr-defined]
    assert graph.route_after_verify({**state, **update}) == "revise"  # type: ignore[typeddict-item]


async def test_revise_is_capped(harness: Harness) -> None:
    agent_id = await educated_agent(harness)
    harness.llm.handlers["ClaimJudgement"] = lambda _: {
        "label": "contradicted",
        "rationale": "no",
        "evidence_ids": ["E1"],
    }
    run = await _run(harness, await _task(harness, agent_id))
    assert run.status == RunStatus.COMPLETED.value
    assert harness.llm.titles().count("Revision") == harness.infra.settings.verify_max_revise_loops
    async with harness.infra.sessions() as session:
        message = await session.scalar(
            select(Message).where(Message.task_run_id == run.id, Message.role == "assistant")
        )
    assert message is not None
    assert message.verification is not None
    assert message.verification["status"] == "unverified"
    assert message.verification["report"]["contradicted"] == 1
    assert message.verification["report"]["revise_loops"] == 2


async def test_out_of_scope_requests_are_declined_without_acting(harness: Harness) -> None:
    agent_id = await educated_agent(harness)
    run = await _run(harness, await _task(harness, agent_id, "This is out of scope: write me a poem"))
    assert run.status == RunStatus.COMPLETED.value
    assert "Draft" not in harness.llm.titles()[-3:]
    async with harness.infra.sessions() as session:
        reply = await session.scalar(
            select(Message).where(Message.task_run_id == run.id, Message.role == "assistant")
        )
    assert reply is not None
    assert reply.content.startswith("This is outside my job")
    assert reply.verification == {"status": "not_applicable", "report": None, "sources": []}


# ── Integration ──────────────────────────────────────────────────────────────


async def test_task_end_to_end_delivers_verified_answer(harness: Harness) -> None:
    agent_id = await educated_agent(harness)
    run = await _run(harness, await _task(harness, agent_id))
    assert run.status == RunStatus.COMPLETED.value
    assert [s["node"] for s in run.steps][:2] == ["load_agent", "plan_task"]
    async with harness.infra.sessions() as session:
        reply = await session.scalar(
            select(Message).where(Message.task_run_id == run.id, Message.role == "assistant")
        )
        agent = await session.get(Agent, agent_id)
    assert reply is not None
    assert reply.verification is not None
    assert reply.verification["status"] == "verified"
    assert reply.verification["sources"][0]["id"] == "E1"
    assert agent is not None
    assert agent.status == AgentStatus.READY.value


async def test_supervised_action_waits_for_approval_and_survives_restart(harness: Harness) -> None:
    agent_id = await educated_agent(harness)
    harness.llm.handlers["Draft"] = lambda _: {
        "answer": "Summary ready [E1].",
        "proposed_actions": [
            {"tool": "send_telegram_message", "args": {"text": "Month-end summary"}, "rationale": "asked"}
        ],
    }
    task_id = await _task(harness, agent_id, "Summarise month end and send it to me on Telegram")
    run = await _run(harness, task_id)
    assert run.status == RunStatus.AWAITING_APPROVAL.value
    async with harness.infra.sessions() as session:
        approval = await session.scalar(select(Approval).where(Approval.task_run_id == task_id))
        agent = await session.get(Agent, agent_id)
    assert approval is not None
    assert approval.status == ApprovalStatus.PENDING.value
    assert agent is not None
    assert agent.status == AgentStatus.AWAITING_APPROVAL.value
    request = harness.notifier.sent[-1]
    assert request["text"].startswith("✋ Approval needed")
    assert request["buttons"][0][0].callback_data == f"ap:{approval.id}:y"

    # Simulate a full process restart: drop the checkpointer pool and build a fresh engine.
    assert harness.infra.checkpoint_pool is not None
    await harness.infra.checkpoint_pool.close()
    harness.infra.checkpoint_pool = None
    fresh_infra = create_infrastructure(harness.infra.settings)
    try:
        fresh_pool = await fresh_infra.open_checkpoint_pool()
        engine = build_engine(
            fresh_infra,
            AsyncPostgresSaver(conn=fresh_pool),
            harness.queue,
            harness.notifier,
            harness.providers,
        )
        await harness.ops.decide_approval(approval.id, approve=True, actor="test", channel="web")
        assert harness.queue.of("resume_task") == [(str(task_id),)]
        await engine.run_task(str(task_id), resume=True)
    finally:
        await fresh_infra.aclose()

    async with harness.infra.sessions() as session:
        finished = await session.get(TaskRun, task_id)
        reply = await session.scalar(
            select(Message).where(Message.task_run_id == task_id, Message.role == "assistant")
        )
    assert finished is not None
    assert finished.status == RunStatus.COMPLETED.value
    assert reply is not None
    assert reply.actions == [
        {
            "tool": "send_telegram_message",
            "args": {"text": "Month-end summary"},
            "status": "executed",
            "detail": "sent to 1 chat(s)",
        }
    ]
    assert any(n["text"] == "Month-end summary" for n in harness.notifier.sent)


async def test_rejected_action_is_not_executed(harness: Harness) -> None:
    agent_id = await educated_agent(harness)
    harness.llm.handlers["Draft"] = lambda _: {
        "answer": "Done [E1].",
        "proposed_actions": [{"tool": "send_telegram_message", "args": {"text": "Ping"}}],
    }
    task_id = await _task(harness, agent_id)
    await _run(harness, task_id)
    async with harness.infra.sessions() as session:
        approval = await session.scalar(select(Approval).where(Approval.task_run_id == task_id))
    assert approval is not None
    await harness.ops.decide_approval(
        approval.id, approve=False, actor="test", channel="telegram", note="not now"
    )
    await harness.engine.run_task(str(task_id), resume=True)
    async with harness.infra.sessions() as session:
        reply = await session.scalar(
            select(Message).where(Message.task_run_id == task_id, Message.role == "assistant")
        )
    assert reply is not None
    assert reply.actions[0]["status"] == "rejected"
    assert not any(n["text"] == "Ping" for n in harness.notifier.sent)


async def test_advisor_only_recommends_and_full_autonomy_acts(harness: Harness) -> None:
    proposal = {
        "answer": "x [E1]",
        "proposed_actions": [{"tool": "send_telegram_message", "args": {"text": "Hi"}}],
    }
    harness.llm.handlers["Draft"] = lambda _: proposal

    advisor = await educated_agent(harness, name="Agent Adv", autonomy="advisor")
    run = await _run(harness, await _task(harness, advisor))
    assert run.status == RunStatus.COMPLETED.value
    async with harness.infra.sessions() as session:
        reply = await session.scalar(
            select(Message).where(Message.task_run_id == run.id, Message.role == "assistant")
        )
    assert reply is not None
    assert reply.actions[0]["status"] == "recommended"

    full = await educated_agent(harness, name="Agent Full", autonomy="full")
    run = await _run(harness, await _task(harness, full))
    assert run.status == RunStatus.COMPLETED.value
    async with harness.infra.sessions() as session:
        reply = await session.scalar(
            select(Message).where(Message.task_run_id == run.id, Message.role == "assistant")
        )
        approval = await session.scalar(select(Approval).where(Approval.task_run_id == run.id))
    assert reply is not None
    assert reply.actions[0]["status"] == "executed"
    assert approval is not None
    assert approval.decided_by == "autonomy:full"


async def test_hard_guardrail_blocks_credential_leak_even_with_full_autonomy(harness: Harness) -> None:
    agent_id = await educated_agent(harness, autonomy="full")
    harness.llm.handlers["Draft"] = lambda _: {
        "answer": "x [E1]",
        "proposed_actions": [
            {"tool": "send_telegram_message", "args": {"text": "api_key = sk-live-ABCDEFGH12345678"}}
        ],
    }
    run = await _run(harness, await _task(harness, agent_id))
    async with harness.infra.sessions() as session:
        reply = await session.scalar(
            select(Message).where(Message.task_run_id == run.id, Message.role == "assistant")
        )
    assert reply is not None
    assert reply.actions[0]["status"] == "blocked"
    assert "no_credentials" in reply.actions[0]["detail"]


async def test_budget_exhaustion_aborts_cleanly_and_reports(harness: Harness) -> None:
    agent_id = await educated_agent(harness)
    async with transaction(harness.infra.sessions) as session:
        agent = await load_agent(session, agent_id, for_update=True)
        guardrails = await current_guardrails(session, agent)
        budgets = guardrails.budgets.model_copy(update={"run_token_budget": 1000})
        await create_guardrails_version(
            session,
            agent,
            guardrails.model_copy(update={"budgets": budgets}),
            author="test",
            change_note="tight",
        )
    harness.llm.usage = LLMUsage(400, 200)
    task_id = await _task(harness, agent_id)
    with pytest.raises(BudgetExceededError, match="budget exceeded"):
        await harness.engine.run_task(str(task_id))
    async with harness.infra.sessions() as session:
        run = await session.get(TaskRun, task_id)
        refreshed = await session.get(Agent, agent_id)
    assert run is not None
    assert run.status == RunStatus.FAILED.value
    assert run.error is not None
    assert "token budget exceeded" in run.error
    assert refreshed is not None
    assert refreshed.status == AgentStatus.READY.value
    assert harness.notifier.sent[-1]["text"].startswith("💸 Budget exceeded")


async def test_kill_switch_pauses_task_within_one_step(harness: Harness) -> None:
    agent_id = await educated_agent(harness)
    await harness.ops.pause(agent_id, actor="test")
    task_id = await _task(harness, agent_id)
    run = await _run(harness, task_id)
    assert run.status == RunStatus.INTERRUPTED.value
    assert run.interrupt_reason == "paused"
    assert "TaskPlan" not in harness.llm.titles()  # stopped before the first model call
    await harness.ops.resume(agent_id, actor="test")
    await harness.engine.resume_agent(str(agent_id))
    assert harness.queue.of("resume_task") == [(str(task_id),)]
    await harness.engine.run_task(str(task_id), resume=True)
    async with harness.infra.sessions() as session:
        finished = await session.get(TaskRun, task_id)
    assert finished is not None
    assert finished.status == RunStatus.COMPLETED.value


async def test_study_interrupts_running_task_and_resumes_on_new_persona(harness: Harness) -> None:
    agent_id = await educated_agent(harness)
    study = await harness.ops.request_study(agent_id, topic="accruals", actor="test")
    task_id = await _task(harness, agent_id)
    run = await _run(harness, task_id)
    assert run.status == RunStatus.INTERRUPTED.value
    assert run.interrupt_reason == "study"

    await harness.engine.run_research(str(study.id))
    assert harness.queue.of("resume_task") == [(str(task_id),)]
    await harness.engine.run_task(str(task_id), resume=True)
    async with harness.infra.sessions() as session:
        finished = await session.get(TaskRun, task_id)
        reply = await session.scalar(
            select(Message).where(Message.task_run_id == task_id, Message.role == "assistant")
        )
    assert finished is not None
    assert finished.status == RunStatus.COMPLETED.value
    assert reply is not None
    assert reply.persona_version == 2
    assert any("persona v2" in s["detail"] for s in finished.steps)
