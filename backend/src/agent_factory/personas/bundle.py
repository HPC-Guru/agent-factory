"""Persona + Education bundle: export to a zip, and import back into Agent Factory."""

from __future__ import annotations

import csv
import io
import uuid
import zipfile
from collections import defaultdict
from datetime import datetime

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import select

from agent_factory.audit import record_audit
from agent_factory.db.models import Agent, AgentStatus, Chunk, Source
from agent_factory.db.session import SessionFactory, transaction
from agent_factory.errors import InvalidInputError
from agent_factory.knowledge.chunking import content_hash
from agent_factory.personas.render import render_knowledge_digest, render_persona_md
from agent_factory.personas.service import (
    compose_persona,
    create_guardrails_version,
    create_persona_version,
    load_agent,
    validate_guardrails,
)
from agent_factory.providers.protocols import EmbeddingProvider
from agent_factory.schemas.persona import Citation, Persona, PersonaContent, ResearchGap
from agent_factory.schemas.research import KnowledgeDomain, ResearchPlan

BUNDLE_FILES = ("persona.md", "persona.json", "knowledge_digest.md", "sources.csv", "chunks.jsonl")
_MAX_IMPORT_CHUNKS = 20_000


class ChunkRecord(BaseModel):
    """One line of chunks.jsonl."""

    model_config = ConfigDict(extra="ignore")

    id: str
    source_id: str
    citation_id: str | None = None
    source_url: str
    source_title: str
    source_type: str
    domain: str
    text: str
    content_hash: str
    retrieved_at: datetime


def _role_title(agent: Agent) -> str:
    try:
        return ResearchPlan.model_validate(agent.research_plan).role_title
    except ValidationError:
        return "Agent"


async def export_bundle(sessions: SessionFactory, agent_id: uuid.UUID) -> tuple[str, bytes]:
    async with sessions() as session:
        agent = await load_agent(session, agent_id)
        persona = await compose_persona(session, agent)
        sources = (await session.scalars(select(Source).where(Source.agent_id == agent_id))).all()
        chunks = (
            await session.scalars(select(Chunk).where(Chunk.agent_id == agent_id).order_by(Chunk.created_at))
        ).all()
        role_title = _role_title(agent)

    citation_by_source = {c.source_id: c.id for c in persona.citations}
    source_summaries = {citation_by_source[s.id]: s.summary for s in sources if s.id in citation_by_source}
    sources_by_id = {s.id: s for s in sources}

    csv_buffer = io.StringIO()
    writer = csv.writer(csv_buffer)
    writer.writerow(["citation_id", "source_id", "url", "title", "source_type", "domain", "retrieved_at"])
    for source in sorted(sources, key=lambda s: (s.domain_key, s.url)):
        writer.writerow(
            [
                citation_by_source.get(source.id, ""),
                str(source.id),
                source.url,
                source.title,
                source.source_type,
                source.domain_key,
                source.retrieved_at.isoformat(),
            ]
        )

    jsonl_lines = []
    for chunk in chunks:
        chunk_source = sources_by_id.get(chunk.source_id)
        if chunk_source is None:
            continue
        record = ChunkRecord(
            id=str(chunk.id),
            source_id=str(chunk_source.id),
            citation_id=citation_by_source.get(chunk_source.id),
            source_url=chunk_source.url,
            source_title=chunk_source.title,
            source_type=chunk_source.source_type,
            domain=chunk.domain_key,
            text=chunk.text,
            content_hash=chunk.content_hash,
            retrieved_at=chunk_source.retrieved_at,
        )
        jsonl_lines.append(record.model_dump_json())

    readme = (
        f"# {persona.name} — Agent Factory export\n\n"
        "- persona.md — paste-ready system prompt with an embedded knowledge digest\n"
        "  (for Claude Projects or any LLM)\n"
        "- persona.json — schema-validated persona; re-import into Agent Factory with chunks.jsonl\n"
        "- knowledge_digest.md — the education, organised by domain, with citations\n"
        "- sources.csv — every source with URL, type, and retrieval date\n"
        "- chunks.jsonl — raw knowledge chunks for other RAG systems (re-embed with your model)\n"
    )
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr("README.md", readme)
        bundle.writestr("persona.md", render_persona_md(persona, role_title=role_title))
        bundle.writestr("persona.json", persona.model_dump_json(indent=2))
        bundle.writestr(
            "knowledge_digest.md",
            render_knowledge_digest(persona, source_summaries=source_summaries, role_title=role_title),
        )
        bundle.writestr("sources.csv", csv_buffer.getvalue())
        bundle.writestr("chunks.jsonl", "\n".join(jsonl_lines) + ("\n" if jsonl_lines else ""))
    slug = "".join(ch if ch.isalnum() else "-" for ch in persona.name.lower()).strip("-") or "agent"
    return f"{slug}-v{persona.version}.zip", archive.getvalue()


def parse_bundle(
    *, zip_bytes: bytes | None, persona_json: bytes | None, chunks_jsonl: bytes | None
) -> tuple[Persona, list[ChunkRecord]]:
    if zip_bytes is not None:
        try:
            with zipfile.ZipFile(io.BytesIO(zip_bytes)) as bundle:
                names = set(bundle.namelist())
                if "persona.json" not in names:
                    raise InvalidInputError("The bundle has no persona.json")
                persona_json = bundle.read("persona.json")
                chunks_jsonl = bundle.read("chunks.jsonl") if "chunks.jsonl" in names else b""
        except zipfile.BadZipFile as exc:
            raise InvalidInputError("The uploaded file is not a valid zip bundle") from exc
    if persona_json is None:
        raise InvalidInputError("persona.json is required")
    try:
        persona = Persona.model_validate_json(persona_json)
    except ValidationError as exc:
        raise InvalidInputError(f"persona.json failed validation: {exc.error_count()} error(s)") from exc
    records: list[ChunkRecord] = []
    for number, line in enumerate((chunks_jsonl or b"").decode("utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        if len(records) >= _MAX_IMPORT_CHUNKS:
            raise InvalidInputError(f"chunks.jsonl exceeds {_MAX_IMPORT_CHUNKS} chunks")
        try:
            records.append(ChunkRecord.model_validate_json(line))
        except ValidationError as exc:
            raise InvalidInputError(f"chunks.jsonl line {number} is invalid") from exc
    return persona, records


async def import_bundle(
    sessions: SessionFactory,
    embeddings: EmbeddingProvider,
    *,
    owner_id: uuid.UUID,
    actor: str,
    persona: Persona,
    chunks: list[ChunkRecord],
) -> uuid.UUID:
    """Re-create an agent: new ids, sources rebuilt from chunks, chunks re-embedded locally."""
    validate_guardrails(persona.guardrails)
    by_source: dict[str, list[ChunkRecord]] = defaultdict(list)
    for record in chunks:
        by_source[record.source_id].append(record)

    vectors: list[list[float]] = []
    texts = [f"{r.source_title}\n{r.text}" for r in chunks]
    for start in range(0, len(texts), 32):
        vectors.extend(await embeddings.embed(texts[start : start + 32], "document"))
    vector_by_chunk = {r.id: v for r, v in zip(chunks, vectors, strict=True)}

    new_agent_id = uuid.uuid4()
    source_map: dict[str, uuid.UUID] = {}
    async with transaction(sessions) as session:
        agent = Agent(
            id=new_agent_id,
            owner_id=owner_id,
            name=persona.name,
            avatar=persona.avatar.model_dump(mode="json"),
            job_description=persona.source_job_description,
            source_types=sorted({c.source_type.value for c in persona.citations}) or ["web"],
            status=AgentStatus.READY.value,
            research_plan=plan_from_persona(persona).model_dump(mode="json"),
        )
        session.add(agent)
        await session.flush()
        citation_by_old = {str(c.source_id): c for c in persona.citations}
        for old_source_id, records in by_source.items():
            first = records[0]
            citation = citation_by_old.get(old_source_id)
            source = Source(
                id=uuid.uuid4(),
                agent_id=new_agent_id,
                url=first.source_url,
                title=first.source_title,
                source_type=first.source_type,
                domain_key=first.domain,
                content_hash=content_hash(first.source_url + "".join(r.text for r in records)),
                retrieved_at=citation.retrieved_at if citation else first.retrieved_at,
                summary=records[0].text if records else "",
            )
            session.add(source)
            source_map[old_source_id] = source.id
        await session.flush()
        seen: set[str] = set()
        for record in chunks:
            digest = content_hash(record.text)
            if digest in seen:
                continue
            seen.add(digest)
            session.add(
                Chunk(
                    agent_id=new_agent_id,
                    source_id=source_map[record.source_id],
                    domain_key=record.domain,
                    text=record.text,
                    content_hash=digest,
                    embedding=vector_by_chunk[record.id],
                    embedding_model=embeddings.model,
                )
            )
        # Citations without chunks keep their metadata as a source row so links stay intact.
        for old_id, citation in citation_by_old.items():
            if old_id in source_map:
                continue
            source = Source(
                id=uuid.uuid4(),
                agent_id=new_agent_id,
                url=citation.url,
                title=citation.title,
                source_type=citation.source_type.value,
                domain_key="imported",
                content_hash=content_hash(citation.url),
                retrieved_at=citation.retrieved_at,
            )
            session.add(source)
            source_map[old_id] = source.id
        await session.flush()

        content = persona.content()
        remapped: list[Citation] = [
            c.model_copy(update={"source_id": source_map[str(c.source_id)]}) for c in content.citations
        ]
        gaps: list[ResearchGap] = list(content.research_gaps)
        imported = PersonaContent.model_validate(
            {
                **content.model_dump(mode="json"),
                "citations": [c.model_dump(mode="json") for c in remapped],
                "research_gaps": [g.model_dump(mode="json") for g in gaps],
                "changelog": [],
            }
        )
        await create_guardrails_version(
            session, agent, persona.guardrails, author=actor, change_note="Imported"
        )
        await create_persona_version(
            session,
            agent,
            imported,
            author=actor,
            change_note=f"Imported from persona v{persona.version} ({persona.id})",
        )
        record_audit(
            session,
            actor=actor,
            action="agent.imported",
            agent_id=new_agent_id,
            target=persona.name,
            details={"source_persona": str(persona.id), "chunks": len(seen)},
        )
    return new_agent_id


def plan_from_persona(persona: Persona) -> ResearchPlan:
    """Imported agents carry no research plan; derive one so Study and Refresh work on them."""
    domains: list[KnowledgeDomain] = []
    for key in dict.fromkeys(c.domain for c in persona.knowledge_summary):
        title = key.replace("_", " ").strip() or "general"
        domains.append(
            KnowledgeDomain(
                key=key,
                name=title.capitalize(),
                description=f"{title} for the role of {persona.name}",
                queries=[f"{title} best practices", f"{title} guide"],
            )
        )
    if not domains:
        domains = [
            KnowledgeDomain(
                key="core_practice",
                name="Core practice",
                description=persona.role_summary[:300] or persona.name,
                queries=[f"{persona.name} best practices"],
            )
        ]
    return ResearchPlan(
        role_title=persona.name,
        role_summary=persona.role_summary,
        core_tasks=persona.capabilities[:12] or [persona.role_summary[:200] or "Assigned work"],
        domains=domains[:6],
    )
