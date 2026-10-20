"""Knowledge Library: browse, search, delete sources, freshness."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import func, or_, select

from agent_factory.api.deps import ContainerDep, UserDep, actor_for, parse_uuid
from agent_factory.api.routes.agents import _owned
from agent_factory.api.schemas import (
    DomainStat,
    KnowledgeHitOut,
    KnowledgeStats,
    SourceOut,
    SourcePage,
)
from agent_factory.audit import record_audit
from agent_factory.db.models import Chunk, Source
from agent_factory.db.session import transaction
from agent_factory.knowledge.store import KnowledgeStore
from agent_factory.personas.service import current_persona_content
from agent_factory.schemas.persona import SourceType
from agent_factory.schemas.research import ResearchPlan

router = APIRouter(prefix="/api/agents/{agent_id}/knowledge", tags=["knowledge"])


@router.get("/sources", response_model=SourcePage, operation_id="listSources")
async def list_sources(
    agent_id: str,
    container: ContainerDep,
    user: UserDep,
    q: str | None = Query(default=None, max_length=200),
    domain: str | None = Query(default=None, max_length=64),
    source_type: SourceType | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> SourcePage:
    agent = await _owned(container, user, agent_id)
    filters = [Source.agent_id == agent.id]
    if q:
        pattern = f"%{q.strip()}%"
        filters.append(
            or_(Source.title.ilike(pattern), Source.url.ilike(pattern), Source.summary.ilike(pattern))
        )
    if domain:
        filters.append(Source.domain_key == domain)
    if source_type:
        filters.append(Source.source_type == source_type.value)
    chunk_count = (
        select(func.count(Chunk.id)).where(Chunk.source_id == Source.id).correlate(Source).scalar_subquery()
    )
    async with container.infra.sessions() as session:
        total = await session.scalar(select(func.count()).select_from(Source).where(*filters))
        rows = (
            await session.execute(
                select(Source, chunk_count)
                .where(*filters)
                .order_by(Source.retrieved_at.desc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
        citation_ids: dict[str, str] = {}
        if agent.persona_version >= 1:
            persona = await current_persona_content(session, agent)
            citation_ids = {str(c.source_id): c.id for c in persona.citations}
    return SourcePage(
        total=int(total or 0),
        items=[
            SourceOut(
                id=source.id,
                url=source.url,
                title=source.title,
                source_type=SourceType(source.source_type),
                domain_key=source.domain_key,
                summary=source.summary,
                excerpts=[str(e) for e in source.excerpts],
                retrieved_at=source.retrieved_at,
                chunk_count=int(count or 0),
                citation_id=citation_ids.get(str(source.id)),
            )
            for source, count in rows
        ],
    )


@router.delete("/sources/{source_id}", status_code=204, operation_id="deleteSource")
async def delete_source(agent_id: str, source_id: str, container: ContainerDep, user: UserDep) -> Response:
    agent = await _owned(container, user, agent_id)
    providers = await container.providers()
    store = KnowledgeStore(
        container.infra.sessions,
        providers.embeddings,
        chunk_max_chars=container.infra.settings.chunk_max_chars,
    )
    source_uuid = parse_uuid(source_id, "source")
    if not await store.delete_source(agent.id, source_uuid):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "source not found")
    async with transaction(container.infra.sessions) as session:
        record_audit(
            session,
            actor=actor_for(user),
            action="knowledge.source_deleted",
            agent_id=agent.id,
            target=source_id,
        )
    return Response(status_code=204)


@router.get("/search", response_model=list[KnowledgeHitOut], operation_id="searchKnowledge")
async def search(
    agent_id: str,
    container: ContainerDep,
    user: UserDep,
    q: str = Query(min_length=2, max_length=500),
    k: int = Query(default=8, ge=1, le=30),
) -> list[KnowledgeHitOut]:
    agent = await _owned(container, user, agent_id)
    providers = await container.providers()
    store = KnowledgeStore(
        container.infra.sessions,
        providers.embeddings,
        chunk_max_chars=container.infra.settings.chunk_max_chars,
    )
    hits = await store.search(agent.id, q, k=k)
    return [
        KnowledgeHitOut(
            source_id=h.source_id,
            url=h.url,
            title=h.title,
            source_type=h.source_type,
            domain_key=h.domain_key,
            text=h.text,
            score=h.score,
            retrieved_at=h.retrieved_at,
        )
        for h in hits
    ]


@router.get("/stats", response_model=KnowledgeStats, operation_id="getKnowledgeStats")
async def stats(agent_id: str, container: ContainerDep, user: UserDep) -> KnowledgeStats:
    agent = await _owned(container, user, agent_id)
    names: dict[str, str] = {}
    if agent.research_plan:
        plan = ResearchPlan.model_validate(agent.research_plan)
        names = {d.key: d.name for d in plan.domains}
    async with container.infra.sessions() as session:
        domain_rows = (
            await session.execute(
                select(
                    Source.domain_key,
                    func.count(Source.id),
                    func.max(Source.retrieved_at),
                    func.min(Source.retrieved_at),
                )
                .where(Source.agent_id == agent.id)
                .group_by(Source.domain_key)
            )
        ).all()
        chunk_rows = dict(
            (
                await session.execute(
                    select(Chunk.domain_key, func.count(Chunk.id))
                    .where(Chunk.agent_id == agent.id)
                    .group_by(Chunk.domain_key)
                )
            ).all()
        )
        type_rows = (
            await session.execute(
                select(Source.source_type, func.count(Source.id))
                .where(Source.agent_id == agent.id)
                .group_by(Source.source_type)
            )
        ).all()
        claims = 0
        if agent.persona_version >= 1:
            claims = len((await current_persona_content(session, agent)).knowledge_summary)
    by_domain = [
        DomainStat(
            domain_key=key,
            name=names.get(key, key.replace("_", " ").capitalize()),
            sources=int(count),
            chunks=int(chunk_rows.get(key, 0)),
            newest=newest,
            oldest=oldest,
        )
        for key, count, newest, oldest in domain_rows
    ]
    by_domain.sort(key=lambda d: -d.sources)
    newest_all = max((d.newest for d in by_domain if d.newest), default=None)
    oldest_all = min((d.oldest for d in by_domain if d.oldest), default=None)
    return KnowledgeStats(
        total_sources=sum(d.sources for d in by_domain),
        total_chunks=sum(int(v) for v in chunk_rows.values()),
        claims=claims,
        by_domain=by_domain,
        by_type={str(t): int(c) for t, c in type_rows},
        newest=newest_all,
        oldest=oldest_all,
    )
