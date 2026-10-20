"""Versioned persona and guardrails storage.

Versions are immutable. An edit or a rollback always creates a new version (rollback copies an
old version forward), so history is append-only and every change is auditable.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agent_factory.audit import record_audit
from agent_factory.config import Settings
from agent_factory.db.models import Agent, GuardrailsVersion, PersonaVersion
from agent_factory.errors import InvalidInputError, NotFoundError
from agent_factory.runtime.catalog import DEFAULT_TOOL_ALLOWLIST, TOOL_CATALOG
from agent_factory.schemas.persona import (
    AutonomyLevel,
    Budgets,
    ChangelogEntry,
    Guardrails,
    Persona,
    PersonaContent,
)


def default_guardrails(settings: Settings, autonomy: AutonomyLevel) -> Guardrails:
    return Guardrails(
        autonomy_level=autonomy,
        tool_allowlist=list(DEFAULT_TOOL_ALLOWLIST),
        blocked_domains=[],
        allowed_action_hosts=[],
        budgets=Budgets(
            run_token_budget=settings.run_token_budget,
            run_cost_budget_usd=settings.run_cost_budget_usd,
            max_actions_per_run=5,
        ),
        require_approval_for=[],
    )


def validate_guardrails(guardrails: Guardrails) -> None:
    unknown = sorted(set(guardrails.tool_allowlist) - set(TOOL_CATALOG))
    if unknown:
        raise InvalidInputError(f"unknown tools in allowlist: {', '.join(unknown)}")
    unknown_approval = sorted(set(guardrails.require_approval_for) - set(TOOL_CATALOG))
    if unknown_approval:
        raise InvalidInputError(f"unknown tools in approval rules: {', '.join(unknown_approval)}")


def diff_fields(before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, Any]]:
    """Top-level field differences; the UI renders text-level diffs side by side."""
    changes = []
    for key in sorted(set(before) | set(after)):
        if key == "changelog":
            continue
        if before.get(key) != after.get(key):
            changes.append({"field": key, "before": before.get(key), "after": after.get(key)})
    return changes


async def load_agent(session: AsyncSession, agent_id: uuid.UUID, *, for_update: bool = False) -> Agent:
    stmt = select(Agent).where(Agent.id == agent_id, Agent.deleted_at.is_(None))
    if for_update:
        stmt = stmt.with_for_update()
    agent = await session.scalar(stmt)
    if agent is None:
        raise NotFoundError("agent", agent_id)
    return agent


# ── Persona versions ─────────────────────────────────────────────────────────


async def persona_version_row(session: AsyncSession, agent_id: uuid.UUID, version: int) -> PersonaVersion:
    row = await session.scalar(
        select(PersonaVersion).where(PersonaVersion.agent_id == agent_id, PersonaVersion.version == version)
    )
    if row is None:
        raise NotFoundError("persona version", f"{agent_id}@{version}")
    return row


async def current_persona_content(session: AsyncSession, agent: Agent) -> PersonaContent:
    if agent.persona_version < 1:
        raise NotFoundError("persona", agent.id)
    row = await persona_version_row(session, agent.id, agent.persona_version)
    return PersonaContent.model_validate(row.content)


async def list_persona_versions(session: AsyncSession, agent_id: uuid.UUID) -> list[PersonaVersion]:
    rows = await session.scalars(
        select(PersonaVersion)
        .where(PersonaVersion.agent_id == agent_id)
        .order_by(PersonaVersion.version.desc())
    )
    return list(rows)


async def create_persona_version(
    session: AsyncSession,
    agent: Agent,
    content: PersonaContent,
    *,
    author: str,
    change_note: str,
) -> int:
    """Append a new immutable persona version and point the agent at it."""
    version = agent.persona_version + 1
    entry = ChangelogEntry(version=version, at=datetime.now(UTC), author=author, summary=change_note[:500])
    stored = content.model_copy(update={"changelog": [*content.changelog, entry][-50:]})
    session.add(
        PersonaVersion(
            agent_id=agent.id,
            version=version,
            content=stored.model_dump(mode="json"),
            change_note=change_note[:500],
            author=author,
        )
    )
    agent.persona_version = version
    agent.name = stored.name
    agent.avatar = stored.avatar.model_dump(mode="json")
    record_audit(
        session,
        actor=author,
        action="persona.version_created",
        agent_id=agent.id,
        target=f"persona v{version}",
        details={"note": change_note},
    )
    await session.flush()
    return version


async def rollback_persona(session: AsyncSession, agent: Agent, target_version: int, *, author: str) -> int:
    row = await persona_version_row(session, agent.id, target_version)
    content = PersonaContent.model_validate(row.content)
    return await create_persona_version(
        session, agent, content, author=author, change_note=f"Rollback to v{target_version}"
    )


# ── Guardrails versions ──────────────────────────────────────────────────────


async def guardrails_version_row(
    session: AsyncSession, agent_id: uuid.UUID, version: int
) -> GuardrailsVersion:
    row = await session.scalar(
        select(GuardrailsVersion).where(
            GuardrailsVersion.agent_id == agent_id, GuardrailsVersion.version == version
        )
    )
    if row is None:
        raise NotFoundError("guardrails version", f"{agent_id}@{version}")
    return row


async def current_guardrails(session: AsyncSession, agent: Agent) -> Guardrails:
    row = await guardrails_version_row(session, agent.id, agent.guardrails_version)
    return Guardrails.model_validate(row.content)


async def list_guardrails_versions(session: AsyncSession, agent_id: uuid.UUID) -> list[GuardrailsVersion]:
    rows = await session.scalars(
        select(GuardrailsVersion)
        .where(GuardrailsVersion.agent_id == agent_id)
        .order_by(GuardrailsVersion.version.desc())
    )
    return list(rows)


async def create_guardrails_version(
    session: AsyncSession,
    agent: Agent,
    guardrails: Guardrails,
    *,
    author: str,
    change_note: str,
) -> int:
    validate_guardrails(guardrails)
    previous: dict[str, Any] = {}
    if agent.guardrails_version >= 1:
        previous = (await guardrails_version_row(session, agent.id, agent.guardrails_version)).content
    version = agent.guardrails_version + 1
    payload = guardrails.model_dump(mode="json")
    session.add(
        GuardrailsVersion(
            agent_id=agent.id,
            version=version,
            content=payload,
            change_note=change_note[:500],
            author=author,
        )
    )
    agent.guardrails_version = version
    record_audit(
        session,
        actor=author,
        action="guardrails.version_created",
        agent_id=agent.id,
        target=f"guardrails v{version}",
        details={"note": change_note, "changes": diff_fields(previous, payload)},
    )
    await session.flush()
    return version


async def rollback_guardrails(
    session: AsyncSession, agent: Agent, target_version: int, *, author: str
) -> int:
    row = await guardrails_version_row(session, agent.id, target_version)
    return await create_guardrails_version(
        session,
        agent,
        Guardrails.model_validate(row.content),
        author=author,
        change_note=f"Rollback to v{target_version}",
    )


# ── Composition ──────────────────────────────────────────────────────────────


async def compose_persona(session: AsyncSession, agent: Agent) -> Persona:
    row = await persona_version_row(session, agent.id, agent.persona_version)
    return Persona.compose(
        persona_id=agent.persona_id,
        agent_id=agent.id,
        version=agent.persona_version,
        guardrails_version=agent.guardrails_version,
        created_at=row.created_at,
        job_description=agent.job_description,
        content=PersonaContent.model_validate(row.content),
        guardrails=await current_guardrails(session, agent),
    )
