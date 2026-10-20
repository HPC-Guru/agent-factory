"""Versioned storage for skills. Every generation or edit writes a new immutable version.

A skill is identified by (agent, name). Its current state is the highest version; retiring a skill
marks all of its versions retired instead of deleting them, so the library keeps its history.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from agent_factory.db.models import Agent, SkillVersion, utcnow
from agent_factory.errors import NotFoundError
from agent_factory.schemas.skills import SkillContent


@dataclass(frozen=True, slots=True)
class StoredSkill:
    agent_id: uuid.UUID
    version: int
    content: SkillContent
    author: str
    change_note: str
    created_at: datetime
    first_created_at: datetime


async def _latest_rows(
    session: AsyncSession, *, owner_id: uuid.UUID, agent_id: uuid.UUID | None
) -> list[SkillVersion]:
    latest = (
        select(SkillVersion.agent_id, SkillVersion.name, func.max(SkillVersion.version).label("version"))
        .join(Agent, Agent.id == SkillVersion.agent_id)
        .where(Agent.owner_id == owner_id, Agent.deleted_at.is_(None), SkillVersion.retired_at.is_(None))
        .group_by(SkillVersion.agent_id, SkillVersion.name)
    )
    if agent_id is not None:
        latest = latest.where(SkillVersion.agent_id == agent_id)
    sub = latest.subquery()
    rows = await session.scalars(
        select(SkillVersion)
        .join(
            sub,
            (SkillVersion.agent_id == sub.c.agent_id)
            & (SkillVersion.name == sub.c.name)
            & (SkillVersion.version == sub.c.version),
        )
        .order_by(SkillVersion.agent_id, SkillVersion.name)
    )
    return list(rows)


async def _first_created(session: AsyncSession, agent_id: uuid.UUID, name: str) -> datetime:
    value = await session.scalar(
        select(func.min(SkillVersion.created_at)).where(
            SkillVersion.agent_id == agent_id, SkillVersion.name == name
        )
    )
    return value or utcnow()


def _stored(row: SkillVersion, first: datetime) -> StoredSkill:
    return StoredSkill(
        agent_id=row.agent_id,
        version=row.version,
        content=SkillContent.model_validate(row.content),
        author=row.author,
        change_note=row.change_note,
        created_at=row.created_at,
        first_created_at=first,
    )


async def list_skills(
    session: AsyncSession, *, owner_id: uuid.UUID, agent_id: uuid.UUID | None = None
) -> list[StoredSkill]:
    rows = await _latest_rows(session, owner_id=owner_id, agent_id=agent_id)
    if not rows:
        return []
    first_created = (
        select(SkillVersion.agent_id, SkillVersion.name, func.min(SkillVersion.created_at))
        .where(SkillVersion.agent_id.in_({row.agent_id for row in rows}))
        .group_by(SkillVersion.agent_id, SkillVersion.name)
    )
    firsts = {(a, n): first for a, n, first in (await session.execute(first_created)).all()}
    return [_stored(row, firsts.get((row.agent_id, row.name), row.created_at)) for row in rows]


async def taken_names(session: AsyncSession, *, owner_id: uuid.UUID, exclude_agent: uuid.UUID) -> set[str]:
    """Names in use by the owner's other agents, so library names stay unique."""
    rows = await _latest_rows(session, owner_id=owner_id, agent_id=None)
    return {r.name for r in rows if r.agent_id != exclude_agent}


async def get_skill(
    session: AsyncSession, agent_id: uuid.UUID, name: str, *, version: int | None = None
) -> StoredSkill:
    stmt = select(SkillVersion).where(SkillVersion.agent_id == agent_id, SkillVersion.name == name)
    if version is None:
        stmt = stmt.where(SkillVersion.retired_at.is_(None)).order_by(SkillVersion.version.desc()).limit(1)
    else:
        stmt = stmt.where(SkillVersion.version == version)
    row = await session.scalar(stmt)
    if row is None:
        raise NotFoundError("skill", name)
    return _stored(row, await _first_created(session, agent_id, name))


async def list_versions(session: AsyncSession, agent_id: uuid.UUID, name: str) -> list[SkillVersion]:
    rows = await session.scalars(
        select(SkillVersion)
        .where(SkillVersion.agent_id == agent_id, SkillVersion.name == name)
        .order_by(SkillVersion.version.desc())
    )
    found = list(rows)
    if not found:
        raise NotFoundError("skill", name)
    return found


async def save_version(
    session: AsyncSession, agent_id: uuid.UUID, content: SkillContent, *, author: str, change_note: str
) -> SkillVersion:
    """Write the next version of a skill (version 1 for a new name; un-retires a retired name)."""
    current = await session.scalar(
        select(func.max(SkillVersion.version)).where(
            SkillVersion.agent_id == agent_id, SkillVersion.name == content.name
        )
    )
    await session.execute(
        update(SkillVersion)
        .where(SkillVersion.agent_id == agent_id, SkillVersion.name == content.name)
        .values(retired_at=None)
    )
    row = SkillVersion(
        agent_id=agent_id,
        name=content.name,
        version=int(current or 0) + 1,
        content=content.model_dump(mode="json"),
        author=author[:120],
        change_note=change_note[:500],
    )
    session.add(row)
    await session.flush()
    return row


async def retire_skill(session: AsyncSession, agent_id: uuid.UUID, name: str) -> None:
    result = await session.execute(
        update(SkillVersion)
        .where(
            SkillVersion.agent_id == agent_id,
            SkillVersion.name == name,
            SkillVersion.retired_at.is_(None),
        )
        .values(retired_at=utcnow())
    )
    if not result.rowcount:  # type: ignore[attr-defined]
        raise NotFoundError("skill", name)
