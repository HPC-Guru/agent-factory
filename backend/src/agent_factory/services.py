"""Agent operations shared by the HTTP API and the Telegram bot.

Each operation commits its database change (with an audit row) before enqueueing work, so a
job never sees state that might still roll back.
"""

from __future__ import annotations

import hashlib
import string
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from arq.connections import ArqRedis
from sqlalchemy import func, select

from agent_factory.audit import record_audit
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
from agent_factory.db.session import transaction
from agent_factory.errors import ConflictError, InvalidInputError, NotFoundError
from agent_factory.events import EventBus
from agent_factory.infra import Infrastructure
from agent_factory.personas.service import create_guardrails_version, default_guardrails, load_agent
from agent_factory.schemas.events import EventType
from agent_factory.schemas.persona import AutonomyLevel, AvatarSpec, SourceType
from agent_factory.schemas.seed import Seed
from agent_factory.schemas.skills import SkillContent, slugify_name
from agent_factory.skills.generator import unique_name
from agent_factory.skills.service import save_version, taken_names

ACTIVE_RESEARCH = (RunStatus.QUEUED.value, RunStatus.RUNNING.value, RunStatus.INTERRUPTED.value)


class JobQueue(Protocol):
    async def enqueue(self, function: str, *args: str, job_id: str | None = None) -> None: ...


class ArqJobQueue:
    def __init__(self, pool: ArqRedis) -> None:
        self._pool = pool

    async def enqueue(self, function: str, *args: str, job_id: str | None = None) -> None:
        await self._pool.enqueue_job(function, *args, _job_id=job_id)


def default_avatar(name: str) -> AvatarSpec:
    words = [w for w in name.replace("-", " ").split() if w]
    if len(words) >= 2 and words[0].lower() == "agent":
        monogram = words[1][:2].upper()
    else:
        monogram = "".join(w[0] for w in words[:2]).upper() or "A"
    hue = int(hashlib.sha256(name.encode("utf-8")).hexdigest()[:4], 16) % 360
    return AvatarSpec(kind="monogram", value=monogram[:2], hue=hue)


@dataclass(frozen=True, slots=True)
class SentMessage:
    conversation_id: uuid.UUID
    message_id: uuid.UUID
    task_run_id: uuid.UUID


class AgentOps:
    def __init__(self, infra: Infrastructure, queue: JobQueue) -> None:
        self.infra = infra
        self.queue = queue
        self.events: EventBus = infra.events

    async def next_default_name(self, owner_id: uuid.UUID) -> str:
        async with self.infra.sessions() as session:
            count = await session.scalar(
                select(func.count()).select_from(Agent).where(Agent.owner_id == owner_id)
            )
        index = int(count or 0)
        letters = string.ascii_uppercase
        suffix = letters[index % 26] + (str(index // 26 + 1) if index >= 26 else "")
        return f"Agent {suffix}"

    async def create_agent(
        self,
        *,
        owner_id: uuid.UUID,
        actor: str,
        job_description: str,
        name: str | None,
        autonomy: AutonomyLevel,
        source_types: list[SourceType],
        avatar: AvatarSpec | None = None,
        seed: Seed | None = None,
    ) -> tuple[Agent, ResearchRun]:
        description = job_description.strip()
        if len(description) < 40:
            raise InvalidInputError("The job description needs at least a few sentences (40+ characters).")
        final_name = (name or "").strip() or await self.next_default_name(owner_id)
        types = list(dict.fromkeys(source_types)) or [SourceType.WEB, SourceType.DOCS]
        async with transaction(self.infra.sessions) as session:
            agent = Agent(
                id=uuid.uuid4(),
                owner_id=owner_id,
                name=final_name[:80],
                avatar=(avatar or default_avatar(final_name)).model_dump(mode="json"),
                job_description=description,
                source_types=[t.value for t in types],
                status=AgentStatus.STUDYING.value,
                seed=seed.model_dump(mode="json") if seed else {},
            )
            session.add(agent)
            await session.flush()
            # Library names are unique per owner: an import that clashes gets this agent's suffix.
            taken = await taken_names(session, owner_id=owner_id, exclude_agent=agent.id) if seed else set()
            suffix = slugify_name(final_name.replace("Agent", "").strip() or final_name)[:16] or "agent"
            for imported in seed.skills if seed else []:
                skill_name = unique_name(imported.name, taken, suffix=suffix)
                taken.add(skill_name)
                await save_version(
                    session,
                    agent.id,
                    SkillContent(
                        name=skill_name,
                        title=imported.title or imported.name.replace("-", " ").capitalize(),
                        description=imported.description,
                        agent_name=agent.name,
                        origin="imported",
                        raw_markdown=imported.raw_markdown,
                        extra_files=imported.extra_files,
                    ),
                    author=actor,
                    change_note=f"Imported from {imported.filename or 'upload'}",
                )
            await create_guardrails_version(
                session,
                agent,
                default_guardrails(self.infra.settings, autonomy),
                author=actor,
                change_note="Initial guardrails",
            )
            run = ResearchRun(
                id=uuid.uuid4(),
                agent_id=agent.id,
                kind=ResearchKind.INITIAL.value,
                thread_id="",
                requested_by=actor,
            )
            run.thread_id = f"factory:{run.id}"
            session.add(run)
            record_audit(
                session,
                actor=actor,
                action="agent.created",
                agent_id=agent.id,
                target=agent.name,
                details={
                    "autonomy": autonomy.value,
                    "source_types": [t.value for t in types],
                    "imported_persona": bool(seed and seed.persona),
                    "imported_skills": [s.name for s in seed.skills] if seed else [],
                },
            )
        await self.events.publish(
            EventType.RESEARCH_STARTED,
            agent_id=agent.id,
            run_id=run.id,
            payload={"kind": "initial", "message": f"{agent.name} is starting its education."},
        )
        await self.queue.enqueue("run_research", str(run.id), job_id=f"research:{run.id}")
        return agent, run

    async def request_study(self, agent_id: uuid.UUID, *, topic: str | None, actor: str) -> ResearchRun:
        kind = ResearchKind.STUDY if topic and topic.strip() else ResearchKind.REFRESH
        async with transaction(self.infra.sessions) as session:
            agent = await load_agent(session, agent_id, for_update=True)
            if agent.persona_version < 1:
                raise ConflictError(f"{agent.name} is still completing its initial education.")
            active = await session.scalar(
                select(ResearchRun.id).where(
                    ResearchRun.agent_id == agent_id, ResearchRun.status.in_(ACTIVE_RESEARCH)
                )
            )
            if active is not None:
                raise ConflictError(f"{agent.name} is already studying.")
            run = ResearchRun(
                id=uuid.uuid4(),
                agent_id=agent_id,
                kind=kind.value,
                topic=topic.strip()[:500] if topic else None,
                thread_id="",
                requested_by=actor,
            )
            run.thread_id = f"factory:{run.id}"
            session.add(run)
            if agent.paused:
                agent.status_before_pause = AgentStatus.STUDYING.value
            else:
                agent.status = AgentStatus.STUDYING.value
            record_audit(
                session,
                actor=actor,
                action=f"study.requested.{kind.value}",
                agent_id=agent_id,
                target=run.topic or "full refresh",
            )
            name = agent.name
        await self.events.publish(
            EventType.RESEARCH_STARTED,
            agent_id=agent_id,
            run_id=run.id,
            payload={
                "kind": kind.value,
                "topic": run.topic,
                "message": f"{name} is studying " + (f"“{run.topic}”." if run.topic else "its whole field."),
            },
        )
        await self.events.publish(
            EventType.AGENT_STATUS, agent_id=agent_id, payload={"status": AgentStatus.STUDYING.value}
        )
        await self.queue.enqueue("run_research", str(run.id), job_id=f"research:{run.id}")
        return run

    async def pause(self, agent_id: uuid.UUID, *, actor: str) -> Agent:
        async with transaction(self.infra.sessions) as session:
            agent = await load_agent(session, agent_id, for_update=True)
            if not agent.paused:
                agent.paused = True
                agent.status_before_pause = agent.status
                agent.status = AgentStatus.PAUSED.value
                record_audit(session, actor=actor, action="agent.paused", agent_id=agent_id)
        await self.events.publish(
            EventType.AGENT_STATUS, agent_id=agent_id, payload={"status": AgentStatus.PAUSED.value}
        )
        return agent

    async def resume(self, agent_id: uuid.UUID, *, actor: str) -> Agent:
        async with transaction(self.infra.sessions) as session:
            agent = await load_agent(session, agent_id, for_update=True)
            if agent.paused:
                agent.paused = False
                agent.status = agent.status_before_pause or AgentStatus.READY.value
                agent.status_before_pause = None
                record_audit(session, actor=actor, action="agent.resumed", agent_id=agent_id)
        await self.events.publish(EventType.AGENT_STATUS, agent_id=agent_id, payload={"status": agent.status})
        await self.queue.enqueue("resume_agent", str(agent_id))
        return agent

    async def send_message(
        self,
        agent_id: uuid.UUID,
        content: str,
        *,
        actor: str,
        conversation_id: uuid.UUID | None = None,
        channel: str = "web",
        telegram_chat_id: int | None = None,
    ) -> SentMessage:
        text = content.strip()
        if not text:
            raise InvalidInputError("Message is empty.")
        async with transaction(self.infra.sessions) as session:
            agent = await load_agent(session, agent_id, for_update=True)
            if agent.persona_version < 1:
                raise ConflictError(f"{agent.name} is still completing its initial education.")
            conversation: Conversation | None = None
            if conversation_id is not None:
                conversation = await session.get(Conversation, conversation_id)
                if conversation is None or conversation.agent_id != agent_id:
                    raise NotFoundError("conversation", conversation_id)
            elif channel == "telegram" and telegram_chat_id is not None:
                conversation = await session.scalar(
                    select(Conversation)
                    .where(
                        Conversation.agent_id == agent_id,
                        Conversation.telegram_chat_id == telegram_chat_id,
                    )
                    .order_by(Conversation.created_at.desc())
                    .limit(1)
                )
            if conversation is None:
                conversation = Conversation(
                    id=uuid.uuid4(),
                    agent_id=agent_id,
                    channel=channel,
                    telegram_chat_id=telegram_chat_id,
                    title=text[:120],
                )
                session.add(conversation)
                await session.flush()
            conversation.updated_at = datetime.now(UTC)
            message = Message(id=uuid.uuid4(), conversation_id=conversation.id, role="user", content=text)
            session.add(message)
            await session.flush()
            run = TaskRun(
                id=uuid.uuid4(),
                agent_id=agent_id,
                conversation_id=conversation.id,
                input=text,
                thread_id="",
                persona_version=agent.persona_version,
                created_at=message.created_at,
            )
            run.thread_id = f"runtime:{run.id}"
            message.task_run_id = run.id
            session.add(run)
            if not agent.paused and agent.status == AgentStatus.READY.value:
                agent.status = AgentStatus.WORKING.value
            record_audit(
                session,
                actor=actor,
                action="task.requested",
                agent_id=agent_id,
                target=f"task {run.id}",
                details={"channel": channel},
            )
            sent = SentMessage(conversation.id, message.id, run.id)
        await self.events.publish(
            EventType.TASK_STARTED,
            agent_id=agent_id,
            run_id=sent.task_run_id,
            payload={"conversation_id": str(sent.conversation_id), "input": text[:300], "channel": channel},
        )
        await self.queue.enqueue("run_task", str(sent.task_run_id), job_id=f"task:{sent.task_run_id}")
        return sent

    async def decide_approval(
        self, approval_id: uuid.UUID, *, approve: bool, actor: str, channel: str, note: str = ""
    ) -> Approval:
        async with transaction(self.infra.sessions) as session:
            approval = await session.scalar(
                select(Approval).where(Approval.id == approval_id).with_for_update()
            )
            if approval is None:
                raise NotFoundError("approval", approval_id)
            if approval.status != ApprovalStatus.PENDING.value:
                raise ConflictError(f"This approval was already {approval.status}.")
            approval.status = (ApprovalStatus.APPROVED if approve else ApprovalStatus.REJECTED).value
            approval.decided_at = datetime.now(UTC)
            approval.decided_by = actor
            approval.decision_channel = channel
            approval.note = note[:1000]
            record_audit(
                session,
                actor=actor,
                action=f"approval.{approval.status}",
                agent_id=approval.agent_id,
                target=approval.tool,
                details={"approval_id": str(approval_id), "channel": channel},
            )
            remaining = await session.scalar(
                select(func.count())
                .select_from(Approval)
                .where(
                    Approval.task_run_id == approval.task_run_id,
                    Approval.status == ApprovalStatus.PENDING.value,
                    Approval.id != approval_id,
                )
            )
        await self.events.publish(
            EventType.AGENT_STATUS,
            agent_id=approval.agent_id,
            payload={"approval_id": str(approval_id), "approval_status": approval.status},
        )
        if not remaining:
            await self.queue.enqueue("resume_task", str(approval.task_run_id))
        return approval

    async def status_text(self, agent_id: uuid.UUID) -> str:
        async with self.infra.sessions() as session:
            agent = await load_agent(session, agent_id)
            pending = await session.scalar(
                select(func.count())
                .select_from(Approval)
                .where(Approval.agent_id == agent_id, Approval.status == ApprovalStatus.PENDING.value)
            )
            sources = await session.scalar(
                select(func.count()).select_from(ResearchRun).where(ResearchRun.agent_id == agent_id)
            )
        return (
            f"{agent.name}: {agent.status.replace('_', ' ')}"
            f"{' (paused)' if agent.paused else ''}\n"
            f"Persona v{agent.persona_version} · guardrails v{agent.guardrails_version}\n"
            f"Research sessions: {sources} · pending approvals: {pending}"
        )
