"""Agents: gallery, creation, lifecycle controls, study, research history, export / import."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, File, HTTPException, Response, UploadFile, status
from sqlalchemy import select

from agent_factory.api.deps import ContainerDep, UserDep, actor_for, parse_uuid
from agent_factory.api.presenters import agent_detail, agent_summaries, research_run_out
from agent_factory.api.schemas import (
    AgentDetail,
    AgentSummary,
    CreateAgentIn,
    CreateAgentOut,
    ImportOut,
    ResearchRunOut,
    StudyIn,
)
from agent_factory.audit import record_audit
from agent_factory.db.models import Agent, ResearchRun
from agent_factory.db.session import transaction
from agent_factory.personas.bundle import export_bundle, import_bundle, parse_bundle
from agent_factory.personas.service import load_agent

router = APIRouter(prefix="/api/agents", tags=["agents"])

_MAX_UPLOAD_BYTES = 50 * 1024 * 1024


async def _owned(container: ContainerDep, user: UserDep, agent_id: str) -> Agent:
    async with container.infra.sessions() as session:
        agent = await load_agent(session, parse_uuid(agent_id, "agent"))
    if agent.owner_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "agent not found")
    return agent


@router.get("", response_model=list[AgentSummary], operation_id="listAgents")
async def list_agents(container: ContainerDep, user: UserDep) -> list[AgentSummary]:
    async with container.infra.sessions() as session:
        agents = list(
            await session.scalars(
                select(Agent)
                .where(Agent.owner_id == user.id, Agent.deleted_at.is_(None))
                .order_by(Agent.created_at.desc())
            )
        )
        return await agent_summaries(session, agents)


@router.post("", response_model=CreateAgentOut, status_code=201, operation_id="createAgent")
async def create_agent(body: CreateAgentIn, container: ContainerDep, user: UserDep) -> CreateAgentOut:
    agent, run = await container.ops.create_agent(
        owner_id=user.id,
        actor=actor_for(user),
        job_description=body.job_description,
        name=body.name,
        autonomy=body.autonomy_level,
        source_types=body.source_types,
        avatar=body.avatar,
        seed=body.seed,
    )
    async with container.infra.sessions() as session:
        [summary] = await agent_summaries(session, [await load_agent(session, agent.id)])
    return CreateAgentOut(agent=summary, research_run_id=run.id)


@router.get("/{agent_id}", response_model=AgentDetail, operation_id="getAgent")
async def get_agent(agent_id: str, container: ContainerDep, user: UserDep) -> AgentDetail:
    agent = await _owned(container, user, agent_id)
    async with container.infra.sessions() as session:
        return await agent_detail(session, agent)


@router.delete("/{agent_id}", status_code=204, operation_id="deleteAgent")
async def delete_agent(agent_id: str, container: ContainerDep, user: UserDep) -> Response:
    agent = await _owned(container, user, agent_id)
    async with transaction(container.infra.sessions) as session:
        row = await load_agent(session, agent.id, for_update=True)
        row.deleted_at = datetime.now(UTC)
        row.paused = True
        record_audit(
            session, actor=actor_for(user), action="agent.deleted", agent_id=agent.id, target=agent.name
        )
    return Response(status_code=204)


@router.post("/{agent_id}/pause", response_model=AgentDetail, operation_id="pauseAgent")
async def pause_agent(agent_id: str, container: ContainerDep, user: UserDep) -> AgentDetail:
    agent = await _owned(container, user, agent_id)
    await container.ops.pause(agent.id, actor=actor_for(user))
    async with container.infra.sessions() as session:
        return await agent_detail(session, await load_agent(session, agent.id))


@router.post("/{agent_id}/resume", response_model=AgentDetail, operation_id="resumeAgent")
async def resume_agent(agent_id: str, container: ContainerDep, user: UserDep) -> AgentDetail:
    agent = await _owned(container, user, agent_id)
    await container.ops.resume(agent.id, actor=actor_for(user))
    async with container.infra.sessions() as session:
        return await agent_detail(session, await load_agent(session, agent.id))


@router.post("/{agent_id}/study", response_model=ResearchRunOut, status_code=202, operation_id="studyAgent")
async def study(agent_id: str, body: StudyIn, container: ContainerDep, user: UserDep) -> ResearchRunOut:
    """Study a topic, or run a full knowledge refresh when `topic` is empty."""
    agent = await _owned(container, user, agent_id)
    run = await container.ops.request_study(agent.id, topic=body.topic, actor=actor_for(user))
    return research_run_out(run)


@router.get("/{agent_id}/research", response_model=list[ResearchRunOut], operation_id="listResearchRuns")
async def list_research(agent_id: str, container: ContainerDep, user: UserDep) -> list[ResearchRunOut]:
    agent = await _owned(container, user, agent_id)
    async with container.infra.sessions() as session:
        runs = await session.scalars(
            select(ResearchRun)
            .where(ResearchRun.agent_id == agent.id)
            .order_by(ResearchRun.created_at.desc())
            .limit(50)
        )
        return [research_run_out(r) for r in runs]


@router.get(
    "/{agent_id}/export",
    operation_id="exportAgent",
    responses={200: {"content": {"application/zip": {}}, "description": "Persona + Education bundle"}},
)
async def export_agent(agent_id: str, container: ContainerDep, user: UserDep) -> Response:
    agent = await _owned(container, user, agent_id)
    if agent.persona_version < 1:
        raise HTTPException(status.HTTP_409_CONFLICT, "This agent has no persona yet")
    filename, payload = await export_bundle(container.infra.sessions, agent.id)
    async with transaction(container.infra.sessions) as session:
        record_audit(
            session, actor=actor_for(user), action="agent.exported", agent_id=agent.id, target=filename
        )
    return Response(
        content=payload,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


async def _read_upload(upload: UploadFile | None) -> bytes | None:
    if upload is None:
        return None
    data = await upload.read(_MAX_UPLOAD_BYTES + 1)
    if len(data) > _MAX_UPLOAD_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Upload is larger than 50 MB")
    return data


@router.post("/import", response_model=ImportOut, status_code=201, operation_id="importAgent")
async def import_agent(
    container: ContainerDep,
    user: UserDep,
    bundle: Annotated[UploadFile | None, File(description="Exported .zip bundle")] = None,
    persona_json: Annotated[UploadFile | None, File(description="persona.json")] = None,
    chunks_jsonl: Annotated[UploadFile | None, File(description="chunks.jsonl")] = None,
) -> ImportOut:
    persona, chunks = parse_bundle(
        zip_bytes=await _read_upload(bundle),
        persona_json=await _read_upload(persona_json),
        chunks_jsonl=await _read_upload(chunks_jsonl),
    )
    providers = await container.providers()
    agent_id = await import_bundle(
        container.infra.sessions,
        providers.embeddings,
        owner_id=user.id,
        actor=actor_for(user),
        persona=persona,
        chunks=chunks,
    )
    return ImportOut(agent_id=agent_id, name=persona.name)
