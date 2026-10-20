"""Turn ORM rows into API models (batched queries, no N+1)."""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import ValidationError
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from agent_factory.api.schemas import (
    AgentDetail,
    AgentSummary,
    KnowledgeCounts,
    ResearchRunOut,
)
from agent_factory.db.models import (
    Agent,
    Approval,
    ApprovalStatus,
    Chunk,
    GuardrailsVersion,
    ResearchRun,
    Source,
)
from agent_factory.schemas.persona import AutonomyLevel, AvatarSpec
from agent_factory.schemas.research import ResearchPlan


def _plan(agent: Agent) -> ResearchPlan | None:
    if not agent.research_plan:
        return None
    try:
        return ResearchPlan.model_validate(agent.research_plan)
    except ValidationError:
        return None


async def _counts(
    session: AsyncSession, model: type[Source] | type[Chunk], ids: list[uuid.UUID]
) -> dict[uuid.UUID, int]:
    rows = await session.execute(
        select(model.agent_id, func.count()).where(model.agent_id.in_(ids)).group_by(model.agent_id)
    )
    return {agent_id: int(count) for agent_id, count in rows.all()}


async def agent_summaries(session: AsyncSession, agents: list[Agent]) -> list[AgentSummary]:
    if not agents:
        return []
    ids = [a.id for a in agents]
    sources = await _counts(session, Source, ids)
    chunks = await _counts(session, Chunk, ids)
    approvals_rows = await session.execute(
        select(Approval.agent_id, func.count())
        .where(Approval.agent_id.in_(ids), Approval.status == ApprovalStatus.PENDING.value)
        .group_by(Approval.agent_id)
    )
    approvals = {agent_id: int(count) for agent_id, count in approvals_rows.all()}
    guardrails_rows = await session.execute(
        select(GuardrailsVersion.agent_id, GuardrailsVersion.content)
        .join(
            Agent,
            and_(
                Agent.id == GuardrailsVersion.agent_id, Agent.guardrails_version == GuardrailsVersion.version
            ),
        )
        .where(GuardrailsVersion.agent_id.in_(ids))
    )
    autonomy = {
        agent_id: AutonomyLevel(content.get("autonomy_level", AutonomyLevel.SUPERVISED.value))
        for agent_id, content in guardrails_rows.all()
    }
    summaries = []
    for agent in agents:
        plan = _plan(agent)
        summaries.append(
            AgentSummary(
                id=agent.id,
                name=agent.name,
                avatar=AvatarSpec.model_validate(agent.avatar),
                status=agent.status,
                paused=agent.paused,
                persona_version=agent.persona_version,
                guardrails_version=agent.guardrails_version,
                autonomy_level=autonomy.get(agent.id, AutonomyLevel.SUPERVISED),
                role_title=plan.role_title if plan else "",
                role_summary=plan.role_summary if plan else "",
                source_types=agent.source_types,
                knowledge=KnowledgeCounts(sources=sources.get(agent.id, 0), chunks=chunks.get(agent.id, 0)),
                pending_approvals=approvals.get(agent.id, 0),
                created_at=agent.created_at,
                updated_at=agent.updated_at,
            )
        )
    return summaries


def research_run_out(run: ResearchRun) -> ResearchRunOut:
    summary: dict[str, Any] = run.summary or {}
    return ResearchRunOut(
        id=run.id,
        kind=run.kind,
        topic=run.topic,
        status=run.status,
        coverage=run.coverage,
        gaps=run.gaps,
        learning=summary.get("learning"),
        learned_summary=str(summary.get("learned_summary", "")),
        tokens_used=run.tokens_used,
        cost_usd=run.cost_usd,
        error=run.error,
        created_at=run.created_at,
        started_at=run.started_at,
        finished_at=run.finished_at,
    )


async def agent_detail(session: AsyncSession, agent: Agent) -> AgentDetail:
    [summary] = await agent_summaries(session, [agent])
    latest = await session.scalar(
        select(ResearchRun)
        .where(ResearchRun.agent_id == agent.id)
        .order_by(ResearchRun.created_at.desc())
        .limit(1)
    )
    return AgentDetail(
        **summary.model_dump(),
        job_description=agent.job_description,
        research_plan=_plan(agent),
        latest_research=research_run_out(latest) if latest else None,
    )
