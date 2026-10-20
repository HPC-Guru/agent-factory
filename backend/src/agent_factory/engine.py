"""Drives the Factory and Runtime graphs against the Postgres checkpointer.

Each job builds fresh providers (so credentials edited in Settings apply immediately), runs or
resumes the graph thread, and maps the outcome (finished, interrupted, failed) onto the
research/task run, the agent's status, events, and notifications.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.types import Command
from sqlalchemy import select

from agent_factory.audit import record_audit
from agent_factory.db.models import (
    Agent,
    AgentStatus,
    Approval,
    ApprovalStatus,
    ResearchKind,
    ResearchRun,
    RunStatus,
    TaskRun,
)
from agent_factory.db.session import transaction
from agent_factory.errors import BudgetExceededError
from agent_factory.factory.graph import FactoryDeps, FactoryGraph
from agent_factory.infra import Infrastructure
from agent_factory.knowledge.store import KnowledgeStore
from agent_factory.logs import bind_context, get_logger, reset_context
from agent_factory.notify import Notifier
from agent_factory.personas.service import current_persona_content, load_agent
from agent_factory.providers.registry import Providers, build_providers
from agent_factory.research.tools import ResearchTool, build_research_tools
from agent_factory.runtime.graph import RuntimeDeps, RuntimeGraph
from agent_factory.schemas.events import EventType
from agent_factory.schemas.persona import SourceType
from agent_factory.schemas.research import ResearchPlan
from agent_factory.services import JobQueue
from agent_factory.skills.generator import generate_skill_set
from agent_factory.skills.service import list_skills, save_version, taken_names
from agent_factory.usage import UsageMeter

log = get_logger(__name__)

ProvidersFactory = Callable[[], Awaitable[Providers]]
ToolsFactory = Callable[[Providers], dict[SourceType, ResearchTool]]


def _now() -> datetime:
    return datetime.now(UTC)


class Engine:
    def __init__(
        self,
        *,
        infra: Infrastructure,
        checkpointer: BaseCheckpointSaver[Any],
        queue: JobQueue,
        notifier: Notifier,
        providers_factory: ProvidersFactory | None = None,
        tools_factory: ToolsFactory | None = None,
    ) -> None:
        self.infra = infra
        self.checkpointer = checkpointer
        self.queue = queue
        self.notifier = notifier
        self._providers_factory = providers_factory or self._default_providers
        self._tools_factory = tools_factory or self._default_tools

    async def _default_providers(self) -> Providers:
        return build_providers(
            self.infra.settings, redis=self.infra.redis, credentials=await self.infra.credentials()
        )

    def _default_tools(self, providers: Providers) -> dict[SourceType, ResearchTool]:
        settings = self.infra.settings
        return build_research_tools(
            providers.search,
            providers.extractor,
            providers.transcripts,
            concurrency=settings.research_concurrency,
            enable_youtube=settings.enable_youtube_transcripts,
        )

    def _knowledge(self, providers: Providers) -> KnowledgeStore:
        return KnowledgeStore(
            self.infra.sessions, providers.embeddings, chunk_max_chars=self.infra.settings.chunk_max_chars
        )

    @staticmethod
    def _config(thread_id: str) -> RunnableConfig:
        return {"configurable": {"thread_id": thread_id}, "recursion_limit": 80}

    # ── Factory ──────────────────────────────────────────────────────────────

    async def run_research(self, research_run_id: str, *, resume: bool = False) -> None:
        run_id = uuid.UUID(research_run_id)
        async with transaction(self.infra.sessions) as session:
            run = await session.get(ResearchRun, run_id)
            if run is None:
                log.warning("research_run_missing", research_run_id=research_run_id)
                return
            if run.status in (RunStatus.COMPLETED.value, RunStatus.FAILED.value, RunStatus.CANCELLED.value):
                return
            run.status = RunStatus.RUNNING.value
            run.started_at = run.started_at or _now()
            agent = await session.get(Agent, run.agent_id)
            assert agent is not None
            if not agent.paused:
                agent.status = AgentStatus.STUDYING.value
            thread_id, agent_id, kind, topic = run.thread_id, run.agent_id, run.kind, run.topic
        reset_context()
        bind_context(agent_id=str(agent_id), run_id=research_run_id, thread_id=thread_id)
        await self.infra.events.publish(
            EventType.AGENT_STATUS, agent_id=agent_id, payload={"status": AgentStatus.STUDYING.value}
        )

        providers = await self._providers_factory()
        try:
            graph = FactoryGraph(
                FactoryDeps(
                    settings=self.infra.settings,
                    providers=providers,
                    sessions=self.infra.sessions,
                    knowledge=self._knowledge(providers),
                    events=self.infra.events,
                    notifier=self.notifier,
                    tools=self._tools_factory(providers),
                    on_published=self._on_published,
                )
            )
            compiled = graph.compile(self.checkpointer)
            config = self._config(thread_id)
            payload: Any
            if resume:
                snapshot = await compiled.aget_state(config)
                payload = Command(resume={i.id: {"resumed": True} for i in snapshot.interrupts})
            else:
                payload = {
                    "agent_id": str(agent_id),
                    "research_run_id": research_run_id,
                    "kind": kind,
                    "topic": topic,
                }
            await compiled.ainvoke(payload, config)
            snapshot = await compiled.aget_state(config)
            if snapshot.interrupts:
                async with transaction(self.infra.sessions) as session:
                    run = await session.get(ResearchRun, run_id)
                    assert run is not None
                    run.status = RunStatus.INTERRUPTED.value
                log.info("research_interrupted", reasons=[i.value for i in snapshot.interrupts])
            graph.finish_run(research_run_id)
        except Exception as exc:
            await self._fail_research(run_id, exc)
            raise
        finally:
            await providers.aclose()

    async def _fail_research(self, run_id: uuid.UUID, exc: Exception) -> None:
        detail = str(exc) or type(exc).__name__
        log.error("research_failed", research_run_id=str(run_id), error=detail, exc_info=exc)
        async with transaction(self.infra.sessions) as session:
            run = await session.get(ResearchRun, run_id)
            if run is None:
                return
            run.status = RunStatus.FAILED.value
            run.error = detail[:2000]
            run.finished_at = _now()
            agent = await session.get(Agent, run.agent_id)
            assert agent is not None
            failed_initial = run.kind == ResearchKind.INITIAL.value
            new_status = AgentStatus.FAILED.value if failed_initial else AgentStatus.READY.value
            if agent.paused:
                agent.status_before_pause = new_status
            else:
                agent.status = new_status
            agent_id, name = agent.id, agent.name
        await self.infra.events.publish(
            EventType.RESEARCH_FAILED,
            agent_id=agent_id,
            run_id=run_id,
            payload={"error": detail[:500], "budget": isinstance(exc, BudgetExceededError)},
        )
        await self.infra.events.publish(
            EventType.AGENT_STATUS, agent_id=agent_id, payload={"status": new_status}
        )
        await self.notifier.notify(agent_id, f"⚠️ {name}: research failed — {detail[:300]}")
        await self._resume_study_waiters(agent_id)

    async def _on_published(self, agent_id: uuid.UUID, version: int, kind: ResearchKind) -> None:
        log.info("persona_published", agent_id=str(agent_id), version=version, kind=kind.value)
        await self._resume_study_waiters(agent_id)
        if kind is ResearchKind.INITIAL and self.infra.settings.skills_auto_generate:
            # Capture the initial education as reusable skills for the library.
            await self.queue.enqueue("generate_skills", str(agent_id), "factory", job_id=f"skills:{agent_id}")

    async def _resume_study_waiters(self, agent_id: uuid.UUID) -> None:
        """Tasks that paused for a Study session continue on the newly published persona."""
        async with self.infra.sessions() as session:
            waiting = await session.scalars(
                select(TaskRun.id).where(
                    TaskRun.agent_id == agent_id,
                    TaskRun.status == RunStatus.INTERRUPTED.value,
                    TaskRun.interrupt_reason == "study",
                )
            )
            ids = [str(i) for i in waiting]
        for task_run_id in ids:
            await self.queue.enqueue("resume_task", task_run_id)

    # ── Runtime ──────────────────────────────────────────────────────────────

    async def run_task(self, task_run_id: str, *, resume: bool = False) -> None:
        run_uuid = uuid.UUID(task_run_id)
        async with transaction(self.infra.sessions) as session:
            run = await session.get(TaskRun, run_uuid)
            if run is None:
                log.warning("task_run_missing", task_run_id=task_run_id)
                return
            if run.status in (RunStatus.COMPLETED.value, RunStatus.FAILED.value, RunStatus.CANCELLED.value):
                return
            run.status = RunStatus.RUNNING.value
            run.interrupt_reason = None
            agent = await session.get(Agent, run.agent_id)
            assert agent is not None
            if not agent.paused and agent.status != AgentStatus.STUDYING.value:
                agent.status = AgentStatus.WORKING.value
            thread_id, agent_id = run.thread_id, run.agent_id
            conversation_id, user_input = run.conversation_id, run.input
            status_now = agent.status
        reset_context()
        bind_context(agent_id=str(agent_id), run_id=task_run_id, thread_id=thread_id)
        await self.infra.events.publish(
            EventType.AGENT_STATUS, agent_id=agent_id, payload={"status": status_now}
        )

        providers = await self._providers_factory()
        try:
            graph = RuntimeGraph(
                RuntimeDeps(
                    settings=self.infra.settings,
                    providers=providers,
                    sessions=self.infra.sessions,
                    knowledge=self._knowledge(providers),
                    events=self.infra.events,
                    notifier=self.notifier,
                )
            )
            compiled = graph.compile(self.checkpointer)
            config = self._config(thread_id)
            payload: Any
            if resume:
                snapshot = await compiled.aget_state(config)
                payload = Command(resume={i.id: {"resumed": True} for i in snapshot.interrupts})
            else:
                payload = {
                    "agent_id": str(agent_id),
                    "task_run_id": task_run_id,
                    "conversation_id": str(conversation_id),
                    "user_input": user_input,
                }
            await compiled.ainvoke(payload, config)
            snapshot = await compiled.aget_state(config)
            if snapshot.interrupts:
                await self._record_task_interrupt(run_uuid, agent_id, snapshot.interrupts[0].value)
        except Exception as exc:
            await self._fail_task(run_uuid, exc)
            raise
        finally:
            await providers.aclose()

    async def _record_task_interrupt(self, run_id: uuid.UUID, agent_id: uuid.UUID, value: Any) -> None:
        reason = str(value.get("reason")) if isinstance(value, dict) else "unknown"
        async with transaction(self.infra.sessions) as session:
            run = await session.get(TaskRun, run_id)
            agent = await session.get(Agent, agent_id)
            assert run is not None
            assert agent is not None
            run.interrupt_reason = reason
            if reason == "approval":
                run.status = RunStatus.AWAITING_APPROVAL.value
                if not agent.paused:
                    agent.status = AgentStatus.AWAITING_APPROVAL.value
            else:
                run.status = RunStatus.INTERRUPTED.value
                if reason == "study" and not agent.paused:
                    agent.status = AgentStatus.STUDYING.value
            status = agent.status
        log.info("task_interrupted", reason=reason)
        await self.infra.events.publish(
            EventType.AGENT_STATUS, agent_id=agent_id, payload={"status": status, "task_interrupt": reason}
        )

    async def _fail_task(self, run_id: uuid.UUID, exc: Exception) -> None:
        detail = str(exc) or type(exc).__name__
        log.error("task_failed", task_run_id=str(run_id), error=detail, exc_info=exc)
        async with transaction(self.infra.sessions) as session:
            run = await session.get(TaskRun, run_id)
            if run is None:
                return
            run.status = RunStatus.FAILED.value
            run.error = detail[:2000]
            run.finished_at = _now()
            agent = await session.get(Agent, run.agent_id)
            assert agent is not None
            if agent.paused:
                agent.status_before_pause = AgentStatus.READY.value
            elif agent.status in (AgentStatus.WORKING.value, AgentStatus.AWAITING_APPROVAL.value):
                agent.status = AgentStatus.READY.value
            agent_id, name, status = agent.id, agent.name, agent.status
        budget = isinstance(exc, BudgetExceededError)
        await self.infra.events.publish(
            EventType.BUDGET_EXCEEDED if budget else EventType.TASK_FAILED,
            agent_id=agent_id,
            run_id=run_id,
            payload={"error": detail[:500]},
        )
        await self.infra.events.publish(EventType.AGENT_STATUS, agent_id=agent_id, payload={"status": status})
        prefix = "💸 Budget exceeded" if budget else "⚠️ Task failed"
        await self.notifier.notify(agent_id, f"{prefix} for {name}: {detail[:300]}")

    # ── Skills ───────────────────────────────────────────────────────────────

    async def generate_skills(self, agent_id: str, actor: str) -> None:
        """Turn the agent's core tasks into versioned Agent Skills grounded in its knowledge."""
        agent_uuid = uuid.UUID(agent_id)
        settings = self.infra.settings
        await self.infra.events.publish(
            EventType.SKILLS_STARTED, agent_id=agent_uuid, payload={"actor": actor}
        )
        try:
            async with self.infra.sessions() as session:
                agent = await load_agent(session, agent_uuid)
                persona = await current_persona_content(session, agent)
                taken = await taken_names(session, owner_id=agent.owner_id, exclude_agent=agent.id)
                owned = [
                    s.content
                    for s in await list_skills(session, owner_id=agent.owner_id, agent_id=agent.id)
                    if s.content.origin in ("imported", "refined")
                ]
                plan = ResearchPlan.model_validate(agent.research_plan) if agent.research_plan else None
                persona_version, agent_name = agent.persona_version, agent.name
            tasks = plan.core_tasks if plan else persona.capabilities
            role_title = plan.role_title if plan else ""
            providers = await self._providers_factory()
            meter = UsageMeter(
                token_budget=settings.research_token_budget,
                cost_budget_usd=settings.research_cost_budget_usd,
                cost_input_per_mtok=settings.llm_cost_input_per_mtok,
                cost_output_per_mtok=settings.llm_cost_output_per_mtok,
            )
            skills, notes = await generate_skill_set(
                llm=providers.llm,
                model=providers.research_model,
                knowledge=self._knowledge(providers),
                settings=settings,
                agent_id=agent_uuid,
                agent_name=agent_name,
                role_title=role_title,
                persona=persona,
                persona_version=persona_version,
                tasks=tasks,
                taken_names=taken,
                meter=meter,
                imported=owned,
            )
            async with transaction(self.infra.sessions) as session:
                for skill in skills:
                    verb = "Refined with" if skill.origin == "refined" else "Generated from"
                    await save_version(
                        session,
                        agent_uuid,
                        skill,
                        author=actor,
                        change_note=f"{verb} persona v{persona_version} research",
                    )
                record_audit(
                    session,
                    actor=actor,
                    action="skills.generated",
                    agent_id=agent_uuid,
                    target=", ".join(s.name for s in skills)[:400],
                    details={
                        "count": len(skills),
                        "persona_version": persona_version,
                        "tokens": meter.tokens,
                    },
                )
        except Exception as exc:
            log.exception("skills_failed", agent_id=agent_id)
            await self.infra.events.publish(
                EventType.SKILLS_FAILED, agent_id=agent_uuid, payload={"error": str(exc)[:500]}
            )
            raise
        await self.infra.events.publish(
            EventType.SKILLS_GENERATED,
            agent_id=agent_uuid,
            payload={"count": len(skills), "names": [s.name for s in skills], "notes": notes},
        )

    async def resume_agent(self, agent_id: str) -> None:
        """After /resume: continue every thread that stopped at the kill switch."""
        agent_uuid = uuid.UUID(agent_id)
        async with self.infra.sessions() as session:
            research = list(
                await session.scalars(
                    select(ResearchRun.id).where(
                        ResearchRun.agent_id == agent_uuid,
                        ResearchRun.status == RunStatus.INTERRUPTED.value,
                    )
                )
            )
            tasks = list(
                await session.scalars(
                    select(TaskRun.id).where(
                        TaskRun.agent_id == agent_uuid,
                        TaskRun.status == RunStatus.INTERRUPTED.value,
                        TaskRun.interrupt_reason == "paused",
                    )
                )
            )
            decided = list(
                await session.scalars(
                    select(TaskRun.id).where(
                        TaskRun.agent_id == agent_uuid,
                        TaskRun.status == RunStatus.AWAITING_APPROVAL.value,
                        ~select(Approval.id)
                        .where(
                            Approval.task_run_id == TaskRun.id,
                            Approval.status == ApprovalStatus.PENDING.value,
                        )
                        .exists(),
                    )
                )
            )
        for run_id in research:
            await self.queue.enqueue("resume_research", str(run_id))
        for task_id in [*tasks, *decided]:
            await self.queue.enqueue("resume_task", str(task_id))
