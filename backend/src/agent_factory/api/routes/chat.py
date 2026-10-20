"""Agent Workspace: conversations, messages (tasks), and task runs."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select

from agent_factory.api.deps import ContainerDep, UserDep, actor_for, parse_uuid
from agent_factory.api.routes.agents import _owned
from agent_factory.api.schemas import (
    ConversationOut,
    MessageOut,
    SendMessageIn,
    SendMessageOut,
    TaskRunOut,
)
from agent_factory.db.models import Agent, Conversation, Message, TaskRun

router = APIRouter(prefix="/api", tags=["workspace"])


@router.get(
    "/agents/{agent_id}/conversations", response_model=list[ConversationOut], operation_id="listConversations"
)
async def list_conversations(agent_id: str, container: ContainerDep, user: UserDep) -> list[ConversationOut]:
    agent = await _owned(container, user, agent_id)
    async with container.infra.sessions() as session:
        rows = await session.scalars(
            select(Conversation)
            .where(Conversation.agent_id == agent.id)
            .order_by(Conversation.updated_at.desc())
            .limit(100)
        )
        return [ConversationOut.model_validate(r) for r in rows]


@router.post(
    "/agents/{agent_id}/messages", response_model=SendMessageOut, status_code=202, operation_id="sendMessage"
)
async def send_message(
    agent_id: str, body: SendMessageIn, container: ContainerDep, user: UserDep
) -> SendMessageOut:
    agent = await _owned(container, user, agent_id)
    sent = await container.ops.send_message(
        agent.id, body.content, actor=actor_for(user), conversation_id=body.conversation_id
    )
    return SendMessageOut(
        conversation_id=sent.conversation_id, message_id=sent.message_id, task_run_id=sent.task_run_id
    )


async def _owned_conversation(container: ContainerDep, user: UserDep, conversation_id: str) -> Conversation:
    async with container.infra.sessions() as session:
        conversation = await session.get(Conversation, parse_uuid(conversation_id, "conversation"))
        if conversation is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "conversation not found")
        owner = await session.scalar(select(Agent.owner_id).where(Agent.id == conversation.agent_id))
    if owner != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "conversation not found")
    return conversation


@router.get(
    "/conversations/{conversation_id}/messages", response_model=list[MessageOut], operation_id="listMessages"
)
async def list_messages(
    conversation_id: str,
    container: ContainerDep,
    user: UserDep,
    limit: int = Query(default=200, ge=1, le=500),
) -> list[MessageOut]:
    conversation = await _owned_conversation(container, user, conversation_id)
    async with container.infra.sessions() as session:
        rows = (
            await session.execute(
                select(Message, TaskRun.status)
                .outerjoin(TaskRun, TaskRun.id == Message.task_run_id)
                .where(Message.conversation_id == conversation.id)
                .order_by(Message.created_at)
                .limit(limit)
            )
        ).all()
    return [
        MessageOut(
            id=m.id,
            role=m.role,
            content=m.content,
            created_at=m.created_at,
            task_run_id=m.task_run_id,
            verification=m.verification,
            actions=m.actions,
            persona_version=m.persona_version,
            task_status=task_status,
        )
        for m, task_status in rows
    ]


@router.get("/task-runs/{task_run_id}", response_model=TaskRunOut, operation_id="getTaskRun")
async def get_task_run(task_run_id: str, container: ContainerDep, user: UserDep) -> TaskRunOut:
    async with container.infra.sessions() as session:
        run = await session.get(TaskRun, parse_uuid(task_run_id, "task run"))
        owner = await session.scalar(select(Agent.owner_id).where(Agent.id == run.agent_id)) if run else None
    if run is None or owner != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "task run not found")
    return TaskRunOut.model_validate(run)


@router.get("/agents/{agent_id}/task-runs", response_model=list[TaskRunOut], operation_id="listTaskRuns")
async def list_task_runs(
    agent_id: str,
    container: ContainerDep,
    user: UserDep,
    limit: int = Query(default=30, ge=1, le=100),
) -> list[TaskRunOut]:
    agent = await _owned(container, user, agent_id)
    async with container.infra.sessions() as session:
        rows = await session.scalars(
            select(TaskRun)
            .where(TaskRun.agent_id == agent.id)
            .order_by(TaskRun.created_at.desc())
            .limit(limit)
        )
        return [TaskRunOut.model_validate(r) for r in rows]
