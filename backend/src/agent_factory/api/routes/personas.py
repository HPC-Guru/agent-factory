"""Persona editor and guardrails editor: versions, diffs, edits, rollback."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, status

from agent_factory.api.deps import ContainerDep, UserDep, actor_for
from agent_factory.api.routes.agents import _owned
from agent_factory.api.schemas import (
    DiffOut,
    FieldChange,
    GuardrailsUpdateIn,
    GuardrailsVersionOut,
    PersonaUpdateIn,
    PersonaVersionOut,
    PolicyOut,
    RollbackIn,
    ToolSpecOut,
    VersionSummary,
)
from agent_factory.db.models import GuardrailsVersion
from agent_factory.db.session import transaction
from agent_factory.personas.service import (
    create_guardrails_version,
    create_persona_version,
    current_persona_content,
    diff_fields,
    guardrails_version_row,
    list_guardrails_versions,
    list_persona_versions,
    load_agent,
    persona_version_row,
    rollback_guardrails,
    rollback_persona,
)
from agent_factory.runtime.catalog import TOOL_CATALOG
from agent_factory.schemas.events import EventType
from agent_factory.schemas.persona import HARD_GUARDRAILS, Guardrails, PersonaContent

router = APIRouter(prefix="/api/agents/{agent_id}", tags=["persona"])
policy_router = APIRouter(prefix="/api/policy", tags=["persona"])


@policy_router.get("", response_model=PolicyOut, operation_id="getPolicy")
async def policy(_: UserDep) -> PolicyOut:
    return PolicyOut(
        tools=[
            ToolSpecOut(
                name=t.name,
                title=t.title,
                description=t.description,
                parameters=t.parameters,
                external_side_effects=t.external_side_effects,
            )
            for t in TOOL_CATALOG.values()
        ],
        hard_guardrails=list(HARD_GUARDRAILS),
    )


# ── Persona ──────────────────────────────────────────────────────────────────


@router.get("/persona", response_model=PersonaVersionOut, operation_id="getPersona")
async def get_persona(agent_id: str, container: ContainerDep, user: UserDep) -> PersonaVersionOut:
    agent = await _owned(container, user, agent_id)
    if agent.persona_version < 1:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This agent has no persona yet")
    async with container.infra.sessions() as session:
        row = await persona_version_row(session, agent.id, agent.persona_version)
    return PersonaVersionOut(
        version=row.version,
        created_at=row.created_at,
        author=row.author,
        change_note=row.change_note,
        content=PersonaContent.model_validate(row.content),
    )


@router.get("/persona/versions", response_model=list[VersionSummary], operation_id="listPersonaVersions")
async def persona_versions(agent_id: str, container: ContainerDep, user: UserDep) -> list[VersionSummary]:
    agent = await _owned(container, user, agent_id)
    async with container.infra.sessions() as session:
        rows = await list_persona_versions(session, agent.id)
    return [VersionSummary.model_validate(r) for r in rows]


@router.get("/persona/versions/{version}", response_model=PersonaVersionOut, operation_id="getPersonaVersion")
async def persona_version(
    agent_id: str, version: int, container: ContainerDep, user: UserDep
) -> PersonaVersionOut:
    agent = await _owned(container, user, agent_id)
    async with container.infra.sessions() as session:
        row = await persona_version_row(session, agent.id, version)
    return PersonaVersionOut(
        version=row.version,
        created_at=row.created_at,
        author=row.author,
        change_note=row.change_note,
        content=PersonaContent.model_validate(row.content),
    )


@router.get("/persona/diff", response_model=DiffOut, operation_id="diffPersona")
async def persona_diff(
    agent_id: str,
    container: ContainerDep,
    user: UserDep,
    from_version: int = Query(alias="from", ge=1),
    to_version: int = Query(alias="to", ge=1),
) -> DiffOut:
    agent = await _owned(container, user, agent_id)
    async with container.infra.sessions() as session:
        before = await persona_version_row(session, agent.id, from_version)
        after = await persona_version_row(session, agent.id, to_version)
    return DiffOut(
        from_version=from_version,
        to_version=to_version,
        changes=[FieldChange(**c) for c in diff_fields(before.content, after.content)],
    )


@router.put("/persona", response_model=PersonaVersionOut, operation_id="updatePersona")
async def update_persona(
    agent_id: str, body: PersonaUpdateIn, container: ContainerDep, user: UserDep
) -> PersonaVersionOut:
    agent = await _owned(container, user, agent_id)
    async with transaction(container.infra.sessions) as session:
        row = await load_agent(session, agent.id, for_update=True)
        current = await current_persona_content(session, row)
        removed = set(body.remove_claim_ids)
        valid_ids = {c.id for c in current.citations}
        standards = [
            s.model_copy(update={"citation_ids": [i for i in s.citation_ids if i in valid_ids]})
            for s in body.quality_standards
        ]
        updated = current.model_copy(
            update={
                "name": body.name.strip(),
                "avatar": body.avatar,
                "role_summary": body.role_summary,
                "system_prompt": body.system_prompt,
                "tone": body.tone,
                "capabilities": [c.strip() for c in body.capabilities if c.strip()],
                "out_of_scope": [c.strip() for c in body.out_of_scope if c.strip()],
                "quality_standards": standards,
                "knowledge_summary": [c for c in current.knowledge_summary if c.id not in removed],
            }
        )
        version = await create_persona_version(
            session, row, updated, author=actor_for(user), change_note=body.change_note
        )
        stored = await persona_version_row(session, agent.id, version)
        result = PersonaVersionOut(
            version=stored.version,
            created_at=stored.created_at,
            author=stored.author,
            change_note=stored.change_note,
            content=PersonaContent.model_validate(stored.content),
        )
    await container.infra.events.publish(
        EventType.PERSONA_UPDATED, agent_id=agent.id, payload={"version": version, "note": body.change_note}
    )
    return result


@router.post("/persona/rollback", response_model=VersionSummary, operation_id="rollbackPersona")
async def persona_rollback(
    agent_id: str, body: RollbackIn, container: ContainerDep, user: UserDep
) -> VersionSummary:
    agent = await _owned(container, user, agent_id)
    async with transaction(container.infra.sessions) as session:
        row = await load_agent(session, agent.id, for_update=True)
        version = await rollback_persona(session, row, body.version, author=actor_for(user))
        stored = await persona_version_row(session, agent.id, version)
        summary = VersionSummary.model_validate(stored)
    await container.infra.events.publish(
        EventType.PERSONA_UPDATED,
        agent_id=agent.id,
        payload={"version": version, "note": f"Rollback to v{body.version}"},
    )
    return summary


# ── Guardrails ───────────────────────────────────────────────────────────────


def _guardrails_out(row: GuardrailsVersion) -> GuardrailsVersionOut:
    return GuardrailsVersionOut(
        version=row.version,
        created_at=row.created_at,
        author=row.author,
        change_note=row.change_note,
        content=Guardrails.model_validate(row.content),
    )


@router.get("/guardrails", response_model=GuardrailsVersionOut, operation_id="getGuardrails")
async def get_guardrails(agent_id: str, container: ContainerDep, user: UserDep) -> GuardrailsVersionOut:
    agent = await _owned(container, user, agent_id)
    async with container.infra.sessions() as session:
        return _guardrails_out(await guardrails_version_row(session, agent.id, agent.guardrails_version))


@router.get(
    "/guardrails/versions", response_model=list[GuardrailsVersionOut], operation_id="listGuardrailsVersions"
)
async def guardrails_versions(
    agent_id: str, container: ContainerDep, user: UserDep
) -> list[GuardrailsVersionOut]:
    agent = await _owned(container, user, agent_id)
    async with container.infra.sessions() as session:
        return [_guardrails_out(r) for r in await list_guardrails_versions(session, agent.id)]


@router.put("/guardrails", response_model=GuardrailsVersionOut, operation_id="updateGuardrails")
async def update_guardrails(
    agent_id: str, body: GuardrailsUpdateIn, container: ContainerDep, user: UserDep
) -> GuardrailsVersionOut:
    agent = await _owned(container, user, agent_id)
    async with transaction(container.infra.sessions) as session:
        row = await load_agent(session, agent.id, for_update=True)
        version = await create_guardrails_version(
            session, row, body.guardrails, author=actor_for(user), change_note=body.change_note
        )
        result = _guardrails_out(await guardrails_version_row(session, agent.id, version))
    await container.infra.events.publish(
        EventType.GUARDRAILS_UPDATED,
        agent_id=agent.id,
        payload={"version": version, "autonomy_level": body.guardrails.autonomy_level.value},
    )
    return result


@router.post("/guardrails/rollback", response_model=GuardrailsVersionOut, operation_id="rollbackGuardrails")
async def guardrails_rollback(
    agent_id: str, body: RollbackIn, container: ContainerDep, user: UserDep
) -> GuardrailsVersionOut:
    agent = await _owned(container, user, agent_id)
    async with transaction(container.infra.sessions) as session:
        row = await load_agent(session, agent.id, for_update=True)
        version = await rollback_guardrails(session, row, body.version, author=actor_for(user))
        result = _guardrails_out(await guardrails_version_row(session, agent.id, version))
    await container.infra.events.publish(
        EventType.GUARDRAILS_UPDATED, agent_id=agent.id, payload={"version": version}
    )
    return result
