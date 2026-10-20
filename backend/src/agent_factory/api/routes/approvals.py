"""Approvals Inbox (mirrored to Telegram) and the audit trail."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select

from agent_factory.api.deps import ContainerDep, UserDep, actor_for, parse_uuid
from agent_factory.api.schemas import ApprovalOut, AuditOut, DecisionIn
from agent_factory.db.models import Agent, Approval, AuditLog

router = APIRouter(prefix="/api", tags=["approvals"])


@router.get("/approvals", response_model=list[ApprovalOut], operation_id="listApprovals")
async def list_approvals(
    container: ContainerDep,
    user: UserDep,
    status_filter: Literal["pending", "approved", "rejected", "expired", "all"] = Query(
        default="pending", alias="status"
    ),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[ApprovalOut]:
    stmt = (
        select(Approval, Agent.name)
        .join(Agent, Agent.id == Approval.agent_id)
        .where(Agent.owner_id == user.id, Agent.deleted_at.is_(None))
        .order_by(Approval.requested_at.desc())
        .limit(limit)
    )
    if status_filter != "all":
        stmt = stmt.where(Approval.status == status_filter)
    async with container.infra.sessions() as session:
        rows = (await session.execute(stmt)).all()
    return [
        ApprovalOut(
            id=a.id,
            agent_id=a.agent_id,
            agent_name=name,
            task_run_id=a.task_run_id,
            tool=a.tool,
            args=a.args,
            rationale=a.rationale,
            preview=a.preview,
            status=a.status,
            requested_at=a.requested_at,
            decided_at=a.decided_at,
            decided_by=a.decided_by,
            decision_channel=a.decision_channel,
            note=a.note,
        )
        for a, name in rows
    ]


@router.post("/approvals/{approval_id}/decision", response_model=ApprovalOut, operation_id="decideApproval")
async def decide(approval_id: str, body: DecisionIn, container: ContainerDep, user: UserDep) -> ApprovalOut:
    approval_uuid = parse_uuid(approval_id, "approval")
    async with container.infra.sessions() as session:
        row = (
            await session.execute(
                select(Approval, Agent)
                .join(Agent, Agent.id == Approval.agent_id)
                .where(Approval.id == approval_uuid)
            )
        ).first()
    if row is None or row[1].owner_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "approval not found")
    agent = row[1]
    decided = await container.ops.decide_approval(
        approval_uuid, approve=body.approve, actor=actor_for(user), channel="web", note=body.note
    )
    return ApprovalOut(
        id=decided.id,
        agent_id=decided.agent_id,
        agent_name=agent.name,
        task_run_id=decided.task_run_id,
        tool=decided.tool,
        args=decided.args,
        rationale=decided.rationale,
        preview=decided.preview,
        status=decided.status,
        requested_at=decided.requested_at,
        decided_at=decided.decided_at,
        decided_by=decided.decided_by,
        decision_channel=decided.decision_channel,
        note=decided.note,
    )


@router.get("/audit", response_model=list[AuditOut], operation_id="listAudit")
async def audit(
    container: ContainerDep,
    user: UserDep,
    agent_id: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[AuditOut]:
    stmt = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)
    if agent_id:
        agent_uuid = parse_uuid(agent_id, "agent")
        async with container.infra.sessions() as session:
            owner = await session.scalar(select(Agent.owner_id).where(Agent.id == agent_uuid))
        if owner != user.id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "agent not found")
        stmt = stmt.where(AuditLog.agent_id == agent_uuid)
    else:
        owned = select(Agent.id).where(Agent.owner_id == user.id)
        stmt = stmt.where((AuditLog.agent_id.in_(owned)) | (AuditLog.agent_id.is_(None)))
    async with container.infra.sessions() as session:
        rows = await session.scalars(stmt)
        return [AuditOut.model_validate(r) for r in rows]
