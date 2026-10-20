"""Skills: per-agent Agent Skills (SKILL.md) and the owner's company-wide skills library."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, File, HTTPException, Query, Response, UploadFile, status
from pydantic import ValidationError
from sqlalchemy import select

from agent_factory.api.deps import ContainerDep, UserDep, actor_for
from agent_factory.api.routes.agents import _owned
from agent_factory.api.schemas import (
    RollbackIn,
    SkillDetail,
    SkillsJobOut,
    SkillSummary,
    SkillUpdateIn,
    SkillVersionOut,
    VersionSummary,
)
from agent_factory.audit import record_audit
from agent_factory.db.models import Agent
from agent_factory.db.session import transaction
from agent_factory.errors import InvalidInputError
from agent_factory.schemas.seed import Seed
from agent_factory.schemas.skills import SkillContent, SkillRuleError
from agent_factory.skills.byo import Upload, parse_uploads
from agent_factory.skills.render import Provenance, skill_files, zip_skill, zip_skill_set
from agent_factory.skills.service import (
    StoredSkill,
    get_skill,
    list_skills,
    list_versions,
    retire_skill,
    save_version,
)

router = APIRouter(prefix="/api", tags=["skills"])

_ZIP_RESPONSE: dict[int | str, dict[str, Any]] = {
    200: {"content": {"application/zip": {}}, "description": "Agent Skills zip"}
}


def _provenance(container: ContainerDep, stored: StoredSkill) -> Provenance:
    settings = container.infra.settings
    return Provenance(
        license=settings.skills_license,
        publisher=settings.skills_publisher,
        version=stored.version,
        created=stored.first_created_at.date().isoformat(),
        updated=stored.created_at.date().isoformat(),
    )


def _summary(stored: StoredSkill, agent_name: str) -> SkillSummary:
    c = stored.content
    return SkillSummary(
        agent_id=stored.agent_id,
        agent_name=agent_name,
        role_title=c.role_title,
        name=c.name,
        title=c.title,
        description=c.description,
        task=c.task,
        version=stored.version,
        persona_version=c.persona_version,
        step_count=len(c.steps),
        source_count=len(c.sources),
        origin=c.origin,
        author=stored.author,
        created_at=stored.first_created_at,
        updated_at=stored.created_at,
    )


async def _detail(container: ContainerDep, agent: Agent, name: str) -> SkillDetail:
    async with container.infra.sessions() as session:
        stored = await get_skill(session, agent.id, name)
        versions = await list_versions(session, agent.id, name)
    summary = _summary(stored, agent.name)
    return SkillDetail(
        **summary.model_dump(),
        content=stored.content,
        files=skill_files(stored.content, _provenance(container, stored)),
        versions=[VersionSummary.model_validate(v) for v in versions],
        license=container.infra.settings.skills_license,
    )


def _zip_response(payload: bytes, filename: str) -> Response:
    return Response(
        content=payload,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _haystack(item: SkillSummary) -> str:
    fields = (item.name, item.title, item.description, item.task, item.role_title, item.agent_name)
    return " ".join(fields).casefold()


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "skills"


# ── Library (all agents) ─────────────────────────────────────────────────────


@router.get("/skills", response_model=list[SkillSummary], operation_id="listSkillLibrary")
async def library(
    container: ContainerDep,
    user: UserDep,
    q: Annotated[str | None, Query(max_length=200)] = None,
) -> list[SkillSummary]:
    """Every current skill across the owner's agents; `q` filters by name, title, task or role."""
    async with container.infra.sessions() as session:
        stored = await list_skills(session, owner_id=user.id)
        rows = await session.execute(select(Agent.id, Agent.name).where(Agent.owner_id == user.id))
        names = dict(rows.all())
    items = [_summary(s, names.get(s.agent_id, "")) for s in stored]
    if q:
        needle = q.casefold()
        items = [i for i in items if needle in _haystack(i)]
    return sorted(items, key=lambda i: i.updated_at, reverse=True)


@router.get("/skills/download", operation_id="downloadSkillLibrary", responses=_ZIP_RESPONSE)
async def download_library(container: ContainerDep, user: UserDep) -> Response:
    async with container.infra.sessions() as session:
        stored = await list_skills(session, owner_id=user.id)
    if not stored:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "The library has no skills yet")
    payload = zip_skill_set(
        [(s.content, _provenance(container, s)) for s in stored], title="Agent Factory skills library"
    )
    async with transaction(container.infra.sessions) as session:
        record_audit(
            session, actor=actor_for(user), action="skills.library_exported", details={"count": len(stored)}
        )
    stamp = datetime.now(UTC).strftime("%Y%m%d")
    return _zip_response(payload, f"skills-library-{stamp}.zip")


# ── Bring your own ───────────────────────────────────────────────────────────


@router.post("/skills/import/preview", response_model=Seed, operation_id="previewSkillImport")
async def preview_import(
    user: UserDep,
    persona: Annotated[UploadFile | None, File(description="persona.json, .md or .txt")] = None,
    skills: Annotated[
        list[UploadFile] | None, File(description="SKILL.md files or zips of skill folders")
    ] = None,
) -> Seed:
    """Parse an existing persona and skills into a seed for a new agent, with any repairs as warnings.

    Nothing is stored: send the returned seed with createAgent to start the education from it.
    """
    del user  # authentication only
    persona_upload = Upload(persona.filename or "persona", await persona.read()) if persona else None
    skill_uploads = [Upload(f.filename or "SKILL.md", await f.read()) for f in skills or []]
    if persona_upload is None and not skill_uploads:
        raise InvalidInputError("Upload a persona file, skills, or both")
    return parse_uploads(persona_upload, skill_uploads)


# ── Per agent ────────────────────────────────────────────────────────────────


@router.get("/agents/{agent_id}/skills", response_model=list[SkillSummary], operation_id="listAgentSkills")
async def agent_skills(agent_id: str, container: ContainerDep, user: UserDep) -> list[SkillSummary]:
    agent = await _owned(container, user, agent_id)
    async with container.infra.sessions() as session:
        stored = await list_skills(session, owner_id=user.id, agent_id=agent.id)
    return [_summary(s, agent.name) for s in stored]


@router.post(
    "/agents/{agent_id}/skills/generate",
    response_model=SkillsJobOut,
    status_code=202,
    operation_id="generateAgentSkills",
)
async def generate(agent_id: str, container: ContainerDep, user: UserDep) -> SkillsJobOut:
    """Queue skill generation from the agent's core tasks (new versions for existing names)."""
    agent = await _owned(container, user, agent_id)
    if agent.persona_version < 1:
        raise HTTPException(status.HTTP_409_CONFLICT, f"{agent.name} is still completing its education")
    await container.ops.queue.enqueue(
        "generate_skills", str(agent.id), actor_for(user), job_id=f"skills:{agent.id}"
    )
    return SkillsJobOut(status="queued", message=f"Turning {agent.name}'s tasks into skills.")


@router.get("/agents/{agent_id}/skills/download", operation_id="downloadAgentSkills", responses=_ZIP_RESPONSE)
async def download_agent_skills(agent_id: str, container: ContainerDep, user: UserDep) -> Response:
    agent = await _owned(container, user, agent_id)
    async with container.infra.sessions() as session:
        stored = await list_skills(session, owner_id=user.id, agent_id=agent.id)
    if not stored:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{agent.name} has no skills yet")
    payload = zip_skill_set(
        [(s.content, _provenance(container, s)) for s in stored], title=f"{agent.name} — skills"
    )
    async with transaction(container.infra.sessions) as session:
        record_audit(
            session,
            actor=actor_for(user),
            action="skills.exported",
            agent_id=agent.id,
            target=f"{len(stored)} skills",
        )
    return _zip_response(payload, f"{_slug(agent.name)}-skills.zip")


@router.get("/agents/{agent_id}/skills/{name}", response_model=SkillDetail, operation_id="getAgentSkill")
async def get_one(agent_id: str, name: str, container: ContainerDep, user: UserDep) -> SkillDetail:
    agent = await _owned(container, user, agent_id)
    return await _detail(container, agent, name)


@router.put("/agents/{agent_id}/skills/{name}", response_model=SkillDetail, operation_id="updateAgentSkill")
async def update(
    agent_id: str, name: str, body: SkillUpdateIn, container: ContainerDep, user: UserDep
) -> SkillDetail:
    """Edit a skill. The name is fixed (it is the folder name); everything else creates a new version."""
    agent = await _owned(container, user, agent_id)
    async with transaction(container.infra.sessions) as session:
        current = await get_skill(session, agent.id, name)
        if current.content.raw_markdown:
            raise InvalidInputError(
                "This skill is still the imported original. Generate skills to refine it into an editable "
                "version (the original stays in history)."
            )
        try:
            content = SkillContent.model_validate(
                {
                    **current.content.model_dump(),
                    **body.model_dump(exclude={"change_note"}),
                }
            )
        except (ValidationError, SkillRuleError) as exc:
            raise InvalidInputError(_validation_message(exc)) from exc
        row = await save_version(
            session,
            agent.id,
            content,
            author=actor_for(user),
            change_note=body.change_note or "Edited in the console",
        )
        record_audit(
            session,
            actor=actor_for(user),
            action="skill.updated",
            agent_id=agent.id,
            target=name,
            details={"version": row.version},
        )
    return await _detail(container, agent, name)


def _validation_message(exc: ValidationError | SkillRuleError) -> str:
    if isinstance(exc, SkillRuleError):
        return str(exc)
    first = exc.errors()[0]
    field = ".".join(str(p) for p in first["loc"])
    return f"{field}: {first['msg']}" if field else str(first["msg"])


@router.get(
    "/agents/{agent_id}/skills/{name}/versions/{version}",
    response_model=SkillVersionOut,
    operation_id="getAgentSkillVersion",
)
async def get_version(
    agent_id: str, name: str, version: int, container: ContainerDep, user: UserDep
) -> SkillVersionOut:
    agent = await _owned(container, user, agent_id)
    async with container.infra.sessions() as session:
        stored = await get_skill(session, agent.id, name, version=version)
    return SkillVersionOut(
        version=stored.version,
        created_at=stored.created_at,
        author=stored.author,
        change_note=stored.change_note,
        content=stored.content,
    )


@router.post(
    "/agents/{agent_id}/skills/{name}/rollback", response_model=SkillDetail, operation_id="rollbackAgentSkill"
)
async def rollback(
    agent_id: str, name: str, body: RollbackIn, container: ContainerDep, user: UserDep
) -> SkillDetail:
    """Forward-only: publish a new version with the content of an earlier one."""
    agent = await _owned(container, user, agent_id)
    async with transaction(container.infra.sessions) as session:
        target = await get_skill(session, agent.id, name, version=body.version)
        row = await save_version(
            session, agent.id, target.content, author=actor_for(user), change_note=f"Restored v{body.version}"
        )
        record_audit(
            session,
            actor=actor_for(user),
            action="skill.rolled_back",
            agent_id=agent.id,
            target=name,
            details={"from_version": body.version, "new_version": row.version},
        )
    return await _detail(container, agent, name)


@router.delete("/agents/{agent_id}/skills/{name}", status_code=204, operation_id="retireAgentSkill")
async def retire(agent_id: str, name: str, container: ContainerDep, user: UserDep) -> Response:
    """Remove a skill from the library. Its versions are kept for the audit trail."""
    agent = await _owned(container, user, agent_id)
    async with transaction(container.infra.sessions) as session:
        await retire_skill(session, agent.id, name)
        record_audit(session, actor=actor_for(user), action="skill.retired", agent_id=agent.id, target=name)
    return Response(status_code=204)


@router.get(
    "/agents/{agent_id}/skills/{name}/download", operation_id="downloadAgentSkill", responses=_ZIP_RESPONSE
)
async def download_one(agent_id: str, name: str, container: ContainerDep, user: UserDep) -> Response:
    agent = await _owned(container, user, agent_id)
    async with container.infra.sessions() as session:
        stored = await get_skill(session, agent.id, name)
    payload = zip_skill(stored.content, _provenance(container, stored))
    return _zip_response(payload, f"{stored.content.name}.zip")
