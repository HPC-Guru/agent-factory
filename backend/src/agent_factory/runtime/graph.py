"""The Runtime ("On Duty") graph.

load_agent → plan_task → act → verify ⇄ revise (capped) → approval_gate → deliver
(plan_task routes out-of-scope requests straight to deliver, which declines them.)

Every node except approval_gate opens with a gate: a paused agent, or one with a pending Study
session, interrupts at that safe checkpoint. When the Study publishes a new persona version the
worker resumes the thread, and the gate reloads the persona so the agent continues on it.
approval_gate has its own interrupt and deliberately no gate, so resume values cannot be matched
to the wrong interrupt.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import interrupt
from sqlalchemy import select

from agent_factory.audit import record_audit
from agent_factory.config import Settings
from agent_factory.db.models import (
    Agent,
    AgentStatus,
    Approval,
    ApprovalStatus,
    Conversation,
    Message,
    ResearchKind,
    ResearchRun,
    RunStatus,
    TaskRun,
)
from agent_factory.db.session import SessionFactory, transaction
from agent_factory.errors import GuardrailViolationError
from agent_factory.events import EventBus
from agent_factory.knowledge.store import KnowledgeStore
from agent_factory.logs import bind_context
from agent_factory.notify import Button, Notifier
from agent_factory.personas.service import current_guardrails, current_persona_content, load_agent
from agent_factory.providers.llm import generate_structured
from agent_factory.providers.registry import Providers
from agent_factory.runtime import prompts
from agent_factory.runtime.catalog import TOOL_CATALOG, is_external
from agent_factory.runtime.guardrails import check_action
from agent_factory.runtime.tools import EvidenceItem, ToolExecutor
from agent_factory.schemas.events import EventType
from agent_factory.schemas.persona import AutonomyLevel, Guardrails, PersonaContent
from agent_factory.schemas.runtime import (
    ActDecision,
    ActionOutcome,
    ClaimJudgement,
    ClaimLabel,
    Draft,
    EvidenceRef,
    ExtractedClaims,
    Revision,
    TaskPlan,
    ToolCall,
    VerificationReport,
    VerifiedClaim,
)
from agent_factory.usage import UsageMeter

_APPROVAL_NAMESPACE = uuid.UUID("5d0f4c38-3f5e-4b39-9d55-1f1b8a0c7e21")
_ACTIVE_RUN_STATUSES = (RunStatus.QUEUED.value, RunStatus.RUNNING.value, RunStatus.INTERRUPTED.value)


class RuntimeState(TypedDict, total=False):
    agent_id: str
    task_run_id: str
    conversation_id: str
    user_input: str
    history: list[dict[str, str]]
    persona_version: int
    persona: dict[str, Any]
    guardrails: dict[str, Any]
    plan: dict[str, Any]
    evidence: list[dict[str, str]]
    tool_log: list[str]
    draft: str
    proposed_actions: list[dict[str, Any]]
    verification: dict[str, Any]
    revise_count: int
    approval_ids: list[str]
    outcomes: list[dict[str, Any]]
    usage: dict[str, float]


class RuntimeDeps:
    def __init__(
        self,
        *,
        settings: Settings,
        providers: Providers,
        sessions: SessionFactory,
        knowledge: KnowledgeStore,
        events: EventBus,
        notifier: Notifier,
    ) -> None:
        self.settings = settings
        self.providers = providers
        self.sessions = sessions
        self.knowledge = knowledge
        self.events = events
        self.notifier = notifier
        self.tools = ToolExecutor(providers=providers, knowledge=knowledge, notifier=notifier)


def approval_id_for(task_run_id: str, index: int, tool: str) -> uuid.UUID:
    return uuid.uuid5(_APPROVAL_NAMESPACE, f"{task_run_id}:{index}:{tool}")


def _add_evidence(
    evidence: list[dict[str, str]], items: tuple[EvidenceItem, ...] | list[EvidenceItem]
) -> list[str]:
    """Append new evidence with sequential ids; return the ids of the given items."""
    index = {(e["url"], e["text"][:200]): e["id"] for e in evidence}
    ids = []
    for item in items:
        key = (item.url, item.text[:200])
        if key in index:
            ids.append(index[key])
            continue
        new_id = f"E{len(evidence) + 1}"
        evidence.append(
            {"id": new_id, "origin": item.origin, "url": item.url, "title": item.title, "text": item.text}
        )
        index[key] = new_id
        ids.append(new_id)
    return ids


class RuntimeGraph:
    def __init__(self, deps: RuntimeDeps) -> None:
        self.deps = deps

    # ── Assembly ─────────────────────────────────────────────────────────────

    def builder(self) -> StateGraph[RuntimeState, None, RuntimeState, RuntimeState]:
        graph: StateGraph[RuntimeState, None, RuntimeState, RuntimeState] = StateGraph(RuntimeState)
        graph.add_node("load_agent", self.load_agent)
        graph.add_node("plan_task", self.plan_task)
        graph.add_node("act", self.act)
        graph.add_node("verify", self.verify)
        graph.add_node("revise", self.revise)
        graph.add_node("approval_gate", self.approval_gate)
        graph.add_node("deliver", self.deliver)
        graph.add_edge(START, "load_agent")
        graph.add_edge("load_agent", "plan_task")
        graph.add_conditional_edges("plan_task", self.route_after_plan, ["act", "deliver"])
        graph.add_edge("act", "verify")
        graph.add_conditional_edges("verify", self.route_after_verify, ["revise", "approval_gate"])
        graph.add_edge("revise", "verify")
        graph.add_edge("approval_gate", "deliver")
        graph.add_edge("deliver", END)
        return graph

    def compile(
        self, checkpointer: BaseCheckpointSaver[Any]
    ) -> CompiledStateGraph[RuntimeState, None, RuntimeState, RuntimeState]:
        return self.builder().compile(checkpointer=checkpointer)

    # ── Helpers ──────────────────────────────────────────────────────────────

    def _meter(self, state: RuntimeState) -> UsageMeter:
        guardrails = Guardrails.model_validate(state["guardrails"]) if state.get("guardrails") else None
        settings = self.deps.settings
        meter = UsageMeter(
            token_budget=guardrails.budgets.run_token_budget if guardrails else settings.run_token_budget,
            cost_budget_usd=(
                guardrails.budgets.run_cost_budget_usd if guardrails else settings.run_cost_budget_usd
            ),
            cost_input_per_mtok=settings.llm_cost_input_per_mtok,
            cost_output_per_mtok=settings.llm_cost_output_per_mtok,
        )
        meter.restore(state.get("usage", {}))
        return meter

    async def _gate(self, state: RuntimeState) -> dict[str, Any]:
        """Pause / Study checkpoint. Returns state updates (a reloaded persona) when resumed."""
        agent_id = uuid.UUID(state["agent_id"])
        async with self.deps.sessions() as session:
            agent = await load_agent(session, agent_id)
            study_run = await session.scalar(
                select(ResearchRun.id)
                .where(
                    ResearchRun.agent_id == agent_id,
                    ResearchRun.kind.in_([ResearchKind.STUDY.value, ResearchKind.REFRESH.value]),
                    ResearchRun.status.in_(_ACTIVE_RUN_STATUSES),
                )
                .limit(1)
            )
            paused = agent.paused
        if paused or study_run is not None:
            interrupt(
                {
                    "reason": "paused" if paused else "study",
                    "agent_id": state["agent_id"],
                    "research_run_id": str(study_run) if study_run else None,
                }
            )
        # Reached on a fresh pass, or after resume. Pick up a persona published meanwhile.
        if state.get("persona_version") and agent.persona_version != state["persona_version"]:
            async with self.deps.sessions() as session:
                agent = await load_agent(session, agent_id)
                persona = await current_persona_content(session, agent)
                guardrails = await current_guardrails(session, agent)
            await self._step(state, "gate", f"Resumed on persona v{agent.persona_version} after studying")
            return {
                "persona": persona.model_dump(mode="json"),
                "persona_version": agent.persona_version,
                "guardrails": guardrails.model_dump(mode="json"),
            }
        return {}

    async def _step(
        self, state: RuntimeState, node: str, detail: str, data: dict[str, Any] | None = None
    ) -> None:
        entry = {"node": node, "detail": detail, "at": datetime.now(UTC).isoformat(), **(data or {})}
        task_run_id = uuid.UUID(state["task_run_id"])
        async with transaction(self.deps.sessions) as session:
            run = await session.get(TaskRun, task_run_id)
            if run is not None:
                run.steps = [*run.steps, entry][-200:]
        await self.deps.events.publish(
            EventType.TASK_STEP,
            agent_id=uuid.UUID(state["agent_id"]),
            run_id=task_run_id,
            payload=entry,
        )

    @staticmethod
    def _view(state: RuntimeState, updates: dict[str, Any]) -> RuntimeState:
        merged: RuntimeState = {**state, **updates}  # type: ignore[typeddict-item]
        return merged

    # ── Nodes ────────────────────────────────────────────────────────────────

    async def load_agent(self, state: RuntimeState) -> dict[str, Any]:
        bind_context(agent_id=state["agent_id"], run_id=state["task_run_id"])
        await self._gate(state)
        agent_id = uuid.UUID(state["agent_id"])
        async with self.deps.sessions() as session:
            agent = await load_agent(session, agent_id)
            persona = await current_persona_content(session, agent)
            guardrails = await current_guardrails(session, agent)
            run = await session.get(TaskRun, uuid.UUID(state["task_run_id"]))
            assert run is not None
            rows = (
                await session.scalars(
                    select(Message)
                    .where(
                        Message.conversation_id == uuid.UUID(state["conversation_id"]),
                        Message.created_at < run.created_at,
                    )
                    .order_by(Message.created_at.desc())
                    .limit(8)
                )
            ).all()
        history = [{"role": m.role, "content": m.content} for m in reversed(rows)]
        await self._step(state, "load_agent", f"Loaded {persona.name}, persona v{agent.persona_version}")
        return {
            "persona": persona.model_dump(mode="json"),
            "persona_version": agent.persona_version,
            "guardrails": guardrails.model_dump(mode="json"),
            "history": history,
            "evidence": [],
            "tool_log": [],
            "revise_count": 0,
            "outcomes": [],
            "usage": state.get("usage", {}),
        }

    async def plan_task(self, state: RuntimeState) -> dict[str, Any]:
        updates = await self._gate(state)
        view = self._view(state, updates)
        meter = self._meter(view)
        persona = PersonaContent.model_validate(view["persona"])
        guardrails = Guardrails.model_validate(view["guardrails"])
        plan = await generate_structured(
            self.deps.providers.llm,
            prompts.plan_task(
                system=prompts.persona_system_prompt(persona, guardrails),
                request=view["user_input"],
                history=view.get("history", []),
            ),
            TaskPlan,
            model=self.deps.providers.agent_model,
            meter=meter,
            max_tokens=1200,
        )
        detail = plan.goal if plan.in_scope else f"Out of scope: {plan.out_of_scope_reason}"
        await self._step(view, "plan_task", detail, {"steps": plan.steps})
        return {**updates, "plan": plan.model_dump(mode="json"), "usage": meter.snapshot()}

    def route_after_plan(self, state: RuntimeState) -> str:
        return "act" if TaskPlan.model_validate(state["plan"]).in_scope else "deliver"

    async def act(self, state: RuntimeState) -> dict[str, Any]:
        updates = await self._gate(state)
        view = self._view(state, updates)
        meter = self._meter(view)
        agent_id = uuid.UUID(view["agent_id"])
        persona = PersonaContent.model_validate(view["persona"])
        guardrails = Guardrails.model_validate(view["guardrails"])
        plan = TaskPlan.model_validate(view["plan"])
        system = prompts.persona_system_prompt(persona, guardrails)
        evidence = list(view.get("evidence", []))
        tool_log = list(view.get("tool_log", []))
        audit_rows: list[dict[str, Any]] = []

        # Ground every task in the agent's own education first.
        grounding = await self.deps.tools.knowledge_search(agent_id, view["user_input"])
        ids = _add_evidence(evidence, grounding.evidence)
        tool_log.append(f"knowledge_search(query=request) → {grounding.summary} {ids}")
        audit_rows.append({"tool": "knowledge_search", "args": {"query": view["user_input"][:200]}})

        for _ in range(self.deps.settings.runtime_max_act_steps):
            decision = await generate_structured(
                self.deps.providers.llm,
                prompts.act_decision(
                    system=system,
                    request=view["user_input"],
                    goal=plan.goal,
                    steps=plan.steps,
                    allowlist=guardrails.tool_allowlist,
                    evidence=evidence,
                    tool_log=tool_log,
                ),
                ActDecision,
                model=self.deps.providers.agent_model,
                meter=meter,
                max_tokens=800,
            )
            calls = decision.tool_calls[:3]
            if decision.ready_to_answer or not calls:
                break
            for call in calls:
                if call.tool not in guardrails.tool_allowlist or is_external(call.tool):
                    tool_log.append(f"{call.tool} skipped: not an allowed read-only tool")
                    continue
                result = await self.deps.tools.run_read_only(agent_id, call.tool, call.args, guardrails)
                new_ids = _add_evidence(evidence, result.evidence)
                arg_text = ", ".join(f"{k}={v[:80]}" for k, v in call.args.items())
                tool_log.append(f"{call.tool}({arg_text}) → {result.summary} {new_ids}")
                audit_rows.append({"tool": call.tool, "args": call.args, "ok": result.ok})
                await self._step(view, "act", f"{TOOL_CATALOG[call.tool].title}: {result.summary}")

        draft = await generate_structured(
            self.deps.providers.llm,
            prompts.compose_draft(
                system=system,
                request=view["user_input"],
                goal=plan.goal,
                allowlist=guardrails.tool_allowlist,
                evidence=evidence,
                history=view.get("history", []),
            ),
            Draft,
            model=self.deps.providers.agent_model,
            meter=meter,
            max_tokens=3000,
            temperature=0.3,
        )
        async with transaction(self.deps.sessions) as session:
            for row in audit_rows:
                record_audit(
                    session,
                    actor=f"agent:{agent_id}",
                    action="tool.call",
                    agent_id=agent_id,
                    target=str(row["tool"]),
                    details={**row, "task_run_id": view["task_run_id"]},
                )
        await self._step(
            view,
            "act",
            f"Drafted answer from {len(evidence)} evidence items",
            {"proposed_actions": [a.tool for a in draft.proposed_actions]},
        )
        return {
            **updates,
            "evidence": evidence,
            "tool_log": tool_log,
            "draft": draft.answer,
            "proposed_actions": [a.model_dump(mode="json") for a in draft.proposed_actions],
            "usage": meter.snapshot(),
        }

    async def verify(self, state: RuntimeState) -> dict[str, Any]:
        """Extract claims → evidence from knowledge, then the live web → label each claim."""
        updates = await self._gate(state)
        view = self._view(state, updates)
        meter = self._meter(view)
        settings = self.deps.settings
        agent_id = uuid.UUID(view["agent_id"])
        guardrails = Guardrails.model_validate(view["guardrails"])
        blocked = tuple(guardrails.blocked_domains)
        evidence = list(view.get("evidence", []))
        verifier = self.deps.providers.verifier_model

        extracted = await generate_structured(
            self.deps.providers.llm,
            prompts.extract_claims(draft=view["draft"], max_claims=settings.verify_max_claims),
            ExtractedClaims,
            model=verifier,
            meter=meter,
            max_tokens=1200,
        )
        verified: list[VerifiedClaim] = []
        for claim in extracted.claims[: settings.verify_max_claims]:
            kb = await self.deps.tools.knowledge_search(agent_id, claim, k=4)
            kb_ids = _add_evidence(evidence, kb.evidence)
            candidate_ids = list(dict.fromkeys(kb_ids))
            pool = [e for e in evidence if e["id"] in candidate_ids]
            judgement = await self._judge(claim, pool, verifier, meter)
            if judgement.label is ClaimLabel.UNVERIFIABLE:
                web = await self.deps.tools.web_search(claim, blocked=blocked, k=3)
                web_items = list(web.evidence)
                if web_items:
                    page = await self.deps.tools.read_page(web_items[0].url, blocked=blocked)
                    web_items.extend(page.evidence)
                web_ids = _add_evidence(evidence, web_items)
                candidate_ids = list(dict.fromkeys([*candidate_ids, *web_ids]))
                pool = [e for e in evidence if e["id"] in candidate_ids]
                if web_ids:
                    judgement = await self._judge(claim, pool, verifier, meter)
            cited = [i for i in judgement.evidence_ids if i in candidate_ids] or (
                candidate_ids if judgement.label is not ClaimLabel.UNVERIFIABLE else []
            )
            verified.append(
                VerifiedClaim(
                    text=claim,
                    label=judgement.label,
                    rationale=judgement.rationale,
                    evidence=[
                        EvidenceRef(
                            id=e["id"],
                            origin="knowledge" if e["origin"] == "knowledge" else "web",
                            url=e["url"],
                            title=e["title"],
                            excerpt=e["text"][:400],
                        )
                        for e in evidence
                        if e["id"] in cited
                    ][:4],
                )
            )
        report = VerificationReport.build(verified, int(view.get("revise_count", 0)))
        await self.deps.events.publish(
            EventType.TASK_VERIFICATION,
            agent_id=agent_id,
            run_id=uuid.UUID(view["task_run_id"]),
            payload={
                "status": report.status,
                "supported": report.supported,
                "contradicted": report.contradicted,
                "unverifiable": report.unverifiable,
                "revise_loops": report.revise_loops,
            },
        )
        await self._step(
            view,
            "verify",
            f"{report.supported} supported · {report.contradicted} contradicted · "
            f"{report.unverifiable} unverifiable",
        )
        return {
            **updates,
            "verification": report.model_dump(mode="json"),
            "evidence": evidence,
            "usage": meter.snapshot(),
        }

    async def _judge(
        self, claim: str, pool: list[dict[str, str]], model: str, meter: UsageMeter
    ) -> ClaimJudgement:
        if not pool:
            return ClaimJudgement(label=ClaimLabel.UNVERIFIABLE, rationale="No evidence found.")
        return await generate_structured(
            self.deps.providers.llm,
            prompts.judge_claim(claim=claim, evidence=pool),
            ClaimJudgement,
            model=model,
            meter=meter,
            max_tokens=600,
            temperature=0.0,
        )

    def route_after_verify(self, state: RuntimeState) -> str:
        report = VerificationReport.model_validate(state["verification"])
        if (
            report.contradicted
            and int(state.get("revise_count", 0)) < self.deps.settings.verify_max_revise_loops
        ):
            return "revise"
        return "approval_gate"

    async def revise(self, state: RuntimeState) -> dict[str, Any]:
        updates = await self._gate(state)
        view = self._view(state, updates)
        meter = self._meter(view)
        persona = PersonaContent.model_validate(view["persona"])
        guardrails = Guardrails.model_validate(view["guardrails"])
        report = VerificationReport.model_validate(view["verification"])
        problems = "\n".join(
            f"- CONTRADICTED: {c.text}\n  Why: {c.rationale}\n"
            f"  Evidence: {', '.join(e.id for e in c.evidence)}"
            for c in report.claims
            if c.label is ClaimLabel.CONTRADICTED
        )
        revision = await generate_structured(
            self.deps.providers.llm,
            prompts.revise(
                system=prompts.persona_system_prompt(persona, guardrails),
                request=view["user_input"],
                draft=view["draft"],
                problems=problems,
                evidence=view.get("evidence", []),
            ),
            Revision,
            model=self.deps.providers.agent_model,
            meter=meter,
            max_tokens=3000,
        )
        count = int(view.get("revise_count", 0)) + 1
        await self._step(view, "revise", f"Revision {count}: corrected {report.contradicted} claim(s)")
        return {**updates, "draft": revision.answer, "revise_count": count, "usage": meter.snapshot()}

    async def approval_gate(self, state: RuntimeState) -> dict[str, Any]:
        guardrails = Guardrails.model_validate(state["guardrails"])
        agent_id = uuid.UUID(state["agent_id"])
        task_run_id = state["task_run_id"]
        outcomes: list[dict[str, Any]] = []
        needs_approval: list[tuple[uuid.UUID, ToolCall]] = []
        auto_approved: list[str] = []
        limit = guardrails.budgets.max_actions_per_run

        for index, raw in enumerate(state.get("proposed_actions", [])):
            call = ToolCall.model_validate(raw)
            if not is_external(call.tool):
                continue
            if index >= limit:
                outcomes.append(
                    ActionOutcome(
                        tool=call.tool,
                        args=call.args,
                        status="blocked",
                        detail=f"exceeds max_actions_per_run ({limit})",
                    ).model_dump(mode="json")
                )
                continue
            try:
                check_action(call.tool, call.args, guardrails)
            except GuardrailViolationError as exc:
                outcomes.append(
                    ActionOutcome(
                        tool=call.tool, args=call.args, status="blocked", detail=str(exc)
                    ).model_dump(mode="json")
                )
                continue
            approval_id = approval_id_for(task_run_id, index, call.tool)
            if guardrails.autonomy_level is AutonomyLevel.ADVISOR:
                outcomes.append(
                    ActionOutcome(
                        tool=call.tool,
                        args=call.args,
                        status="recommended",
                        detail="Advisor autonomy: recommended, not executed",
                    ).model_dump(mode="json")
                )
            elif (
                guardrails.autonomy_level is AutonomyLevel.FULL
                and call.tool not in guardrails.require_approval_for
            ):
                auto_approved.append(str(approval_id))
                needs_approval.append((approval_id, call))
            else:
                needs_approval.append((approval_id, call))

        if not needs_approval:
            return {"outcomes": outcomes, "approval_ids": []}

        created: list[Approval] = []
        async with transaction(self.deps.sessions) as session:
            for approval_id, call in needs_approval:
                if await session.get(Approval, approval_id) is not None:
                    continue
                auto = str(approval_id) in auto_approved
                row = Approval(
                    id=approval_id,
                    agent_id=agent_id,
                    task_run_id=uuid.UUID(task_run_id),
                    tool=call.tool,
                    args=call.args,
                    rationale=call.rationale,
                    preview=_action_preview(call),
                    status=ApprovalStatus.APPROVED.value if auto else ApprovalStatus.PENDING.value,
                    decided_at=datetime.now(UTC) if auto else None,
                    decided_by="autonomy:full" if auto else None,
                    decision_channel="policy" if auto else None,
                )
                session.add(row)
                record_audit(
                    session,
                    actor=f"agent:{agent_id}",
                    action="approval.auto_approved" if auto else "approval.requested",
                    agent_id=agent_id,
                    target=call.tool,
                    details={"approval_id": str(approval_id), "args": call.args},
                )
                if not auto:
                    created.append(row)

        pending_ids = [str(a) for a, _ in needs_approval if str(a) not in auto_approved]
        for row in created:
            await self.deps.events.publish(
                EventType.TASK_APPROVAL_REQUIRED,
                agent_id=agent_id,
                run_id=uuid.UUID(task_run_id),
                payload={"approval_id": str(row.id), "tool": row.tool, "preview": row.preview},
            )
            await self.deps.notifier.notify(
                agent_id,
                f"✋ Approval needed\n{row.preview}",
                buttons=[
                    [
                        Button("✅ Approve", f"ap:{row.id}:y"),
                        Button("❌ Reject", f"ap:{row.id}:n"),
                    ]
                ],
            )
        if pending_ids:
            interrupt({"reason": "approval", "approval_ids": pending_ids})
        return {"outcomes": outcomes, "approval_ids": [str(a) for a, _ in needs_approval]}

    async def deliver(self, state: RuntimeState) -> dict[str, Any]:
        updates = await self._gate(state)
        view = self._view(state, updates)
        agent_id = uuid.UUID(view["agent_id"])
        task_run_id = uuid.UUID(view["task_run_id"])
        plan = TaskPlan.model_validate(view["plan"])
        guardrails = Guardrails.model_validate(view["guardrails"])
        outcomes = [ActionOutcome.model_validate(o) for o in view.get("outcomes", [])]
        meter = self._meter(view)

        if not plan.in_scope:
            answer = f"This is outside my job, so I won't take it on. {plan.out_of_scope_reason}".strip()
            verification_payload: dict[str, Any] = {"status": "not_applicable", "report": None, "sources": []}
        else:
            answer = view["draft"]
            outcomes.extend(await self._execute_approved(view, guardrails))
            report = VerificationReport.model_validate(view["verification"])
            cited_ids = {e.id for c in report.claims for e in c.evidence}
            sources = [
                {"id": e["id"], "url": e["url"], "title": e["title"], "origin": e["origin"]}
                for e in view.get("evidence", [])
                if e["id"] in cited_ids or f"[{e['id']}]" in answer
            ]
            verification_payload = {
                "status": report.status,
                "report": report.model_dump(mode="json"),
                "sources": sources,
            }

        async with transaction(self.deps.sessions) as session:
            message = Message(
                conversation_id=uuid.UUID(view["conversation_id"]),
                role="assistant",
                content=answer,
                task_run_id=task_run_id,
                verification=verification_payload,
                actions=[o.model_dump(mode="json") for o in outcomes],
                persona_version=int(view["persona_version"]),
            )
            session.add(message)
            run = await session.get(TaskRun, task_run_id)
            assert run is not None
            run.status = RunStatus.COMPLETED.value
            run.finished_at = datetime.now(UTC)
            run.tokens_used = meter.tokens
            run.cost_usd = meter.cost_usd
            run.interrupt_reason = None
            agent = await session.get(Agent, agent_id)
            assert agent is not None
            if agent.paused:
                agent.status_before_pause = AgentStatus.READY.value
            elif agent.status in (AgentStatus.WORKING.value, AgentStatus.AWAITING_APPROVAL.value):
                agent.status = AgentStatus.READY.value
            conversation = await session.get(Conversation, uuid.UUID(view["conversation_id"]))
            await session.flush()
            message_id = message.id
            chat_id = conversation.telegram_chat_id if conversation else None

        await self.deps.events.publish(
            EventType.TASK_COMPLETED,
            agent_id=agent_id,
            run_id=task_run_id,
            payload={
                "message_id": str(message_id),
                "conversation_id": view["conversation_id"],
                "verification": verification_payload["status"],
                "actions": [o.status for o in outcomes],
            },
        )
        await self.deps.events.publish(
            EventType.AGENT_STATUS, agent_id=agent_id, payload={"status": AgentStatus.READY.value}
        )
        if chat_id is not None:
            await self.deps.notifier.notify(
                agent_id, telegram_answer(answer, verification_payload, outcomes), chat_id=chat_id
            )
        return {
            **updates,
            "outcomes": [o.model_dump(mode="json") for o in outcomes],
            "usage": meter.snapshot(),
        }

    async def _execute_approved(self, view: RuntimeState, guardrails: Guardrails) -> list[ActionOutcome]:
        approval_ids = [uuid.UUID(a) for a in view.get("approval_ids", [])]
        if not approval_ids:
            return []
        agent_id = uuid.UUID(view["agent_id"])
        async with self.deps.sessions() as session:
            rows = (await session.scalars(select(Approval).where(Approval.id.in_(approval_ids)))).all()
            run = await session.get(TaskRun, uuid.UUID(view["task_run_id"]))
            assert run is not None
            already = {s.get("approval_id") for s in run.steps if s.get("node") == "action_executed"}
        outcomes: list[ActionOutcome] = []
        for row in sorted(rows, key=lambda r: r.requested_at):
            args = {k: str(v) for k, v in row.args.items()}
            if row.status != ApprovalStatus.APPROVED.value:
                outcomes.append(
                    ActionOutcome(tool=row.tool, args=args, status="rejected", detail=row.note or "rejected")
                )
                continue
            if str(row.id) in already:
                outcomes.append(
                    ActionOutcome(tool=row.tool, args=args, status="executed", detail="already executed")
                )
                continue
            outcome = await self.deps.tools.run_external(agent_id, row.tool, args, guardrails)
            outcomes.append(outcome)
            await self._step(
                view,
                "action_executed",
                f"{TOOL_CATALOG[row.tool].title}: {outcome.status} ({outcome.detail})",
                {"approval_id": str(row.id)},
            )
            async with transaction(self.deps.sessions) as session:
                record_audit(
                    session,
                    actor=f"agent:{agent_id}",
                    action=f"action.{outcome.status}",
                    agent_id=agent_id,
                    target=row.tool,
                    details={"approval_id": str(row.id), "detail": outcome.detail},
                )
        return outcomes


def _action_preview(call: ToolCall) -> str:
    spec = TOOL_CATALOG.get(call.tool)
    title = spec.title if spec else call.tool
    lines = [f"{title}"]
    for key, value in call.args.items():
        lines.append(f"{key}: {value[:600]}")
    if call.rationale:
        lines.append(f"Why: {call.rationale[:300]}")
    return "\n".join(lines)


def telegram_answer(answer: str, verification: dict[str, Any], outcomes: list[ActionOutcome]) -> str:
    status_line = {
        "verified": "✅ Verified against sources",
        "partially_verified": "🟡 Partially verified",
        "unverified": "⚠️ Not verified",
        "no_claims": "ℹ️ No factual claims to verify",
        "not_applicable": "",
    }.get(str(verification.get("status")), "")
    parts = [answer[:3200]]
    report = verification.get("report") or {}
    flagged = [c["text"] for c in report.get("claims", []) if c.get("label") != "supported"]
    if status_line:
        parts.append(status_line)
    if flagged:
        parts.append("Unverified or contradicted:\n" + "\n".join(f"• {c[:200]}" for c in flagged[:5]))
    sources = verification.get("sources") or []
    if sources:
        parts.append(
            "Sources:\n" + "\n".join(f"[{s['id']}] {s['title'][:80]} — {s['url']}" for s in sources[:6])
        )
    if outcomes:
        parts.append("Actions:\n" + "\n".join(f"• {o.tool}: {o.status} — {o.detail[:120]}" for o in outcomes))
    return "\n\n".join(parts)[:4000]
