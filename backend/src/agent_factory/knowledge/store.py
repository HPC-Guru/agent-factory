"""Per-agent knowledge base: sources, chunks, embeddings (pgvector), dedupe, and search."""

from __future__ import annotations

import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, func, select

from agent_factory.db.models import Chunk, Source
from agent_factory.db.session import SessionFactory, transaction
from agent_factory.knowledge.chunking import chunks_from_notes, content_hash
from agent_factory.providers.protocols import EmbeddingProvider
from agent_factory.schemas.research import Finding

_EMBED_BATCH = 32


@dataclass(frozen=True, slots=True)
class KnowledgeHit:
    chunk_id: uuid.UUID
    source_id: uuid.UUID
    url: str
    title: str
    source_type: str
    domain_key: str
    text: str
    score: float
    retrieved_at: datetime


@dataclass(frozen=True, slots=True)
class StoredSource:
    id: uuid.UUID
    url: str
    title: str
    source_type: str
    domain_key: str
    retrieved_at: datetime
    is_new: bool
    chunk_count: int


@dataclass(frozen=True, slots=True)
class AddResult:
    sources: list[StoredSource]
    duplicate_findings: int
    chunks_added: int


class KnowledgeStore:
    def __init__(
        self, sessions: SessionFactory, embeddings: EmbeddingProvider, *, chunk_max_chars: int
    ) -> None:
        self._sessions = sessions
        self._embeddings = embeddings
        self._chunk_max_chars = chunk_max_chars

    async def known_urls(self, agent_id: uuid.UUID) -> frozenset[str]:
        async with self._sessions() as session:
            rows = await session.scalars(select(Source.url).where(Source.agent_id == agent_id))
            return frozenset(rows)

    async def add_findings(
        self, agent_id: uuid.UUID, research_run_id: uuid.UUID | None, findings: list[Finding]
    ) -> AddResult:
        """Store findings. Duplicate URLs or content hashes are merged, never stored twice."""
        unique: dict[str, Finding] = {}
        seen_hashes: set[str] = set()
        duplicates = 0
        for finding in findings:
            if not finding.notes.relevant:
                continue
            if finding.url in unique or finding.content_hash in seen_hashes:
                duplicates += 1
                continue
            unique[finding.url] = finding
            seen_hashes.add(finding.content_hash)

        planned: list[tuple[Finding, list[str]]] = [
            (f, chunks_from_notes(f.notes, max_chars=self._chunk_max_chars)) for f in unique.values()
        ]
        texts = [text for _, chunks in planned for text in chunks]
        titles = [f.title for f, chunks in planned for _ in chunks]
        vectors: list[list[float]] = []
        for start in range(0, len(texts), _EMBED_BATCH):
            batch = [
                f"{title}\n{text}"
                for title, text in zip(
                    titles[start : start + _EMBED_BATCH],
                    texts[start : start + _EMBED_BATCH],
                    strict=True,
                )
            ]
            vectors.extend(await self._embeddings.embed(batch, "document"))

        stored: list[StoredSource] = []
        chunks_added = 0
        cursor = 0
        async with transaction(self._sessions) as session:
            existing_hashes = set(
                await session.scalars(select(Chunk.content_hash).where(Chunk.agent_id == agent_id))
            )
            for finding, chunk_texts in planned:
                chunk_vectors = vectors[cursor : cursor + len(chunk_texts)]
                cursor += len(chunk_texts)
                source = await session.scalar(
                    select(Source).where(Source.agent_id == agent_id, Source.url == finding.url)
                )
                is_new = source is None
                if source is None:
                    source = Source(
                        id=uuid.uuid4(),
                        agent_id=agent_id,
                        url=finding.url,
                        content_hash=finding.content_hash,
                        retrieved_at=finding.retrieved_at,
                        title=finding.title,
                        source_type=finding.source_type.value,
                        domain_key=finding.domain_key,
                    )
                    session.add(source)
                elif source.content_hash != finding.content_hash:
                    # Refreshed and changed: replace its chunks with the new notes.
                    await session.execute(delete(Chunk).where(Chunk.source_id == source.id))
                    existing_hashes = set(
                        await session.scalars(select(Chunk.content_hash).where(Chunk.agent_id == agent_id))
                    )
                source.research_run_id = research_run_id
                source.title = finding.title[:1000]
                source.query = finding.query
                source.summary = finding.notes.summary
                source.excerpts = list(finding.notes.excerpts)
                source.content_hash = finding.content_hash
                source.retrieved_at = finding.retrieved_at
                await session.flush()
                added_here = 0
                for text, vector in zip(chunk_texts, chunk_vectors, strict=True):
                    digest = content_hash(text)
                    if digest in existing_hashes:
                        continue
                    existing_hashes.add(digest)
                    session.add(
                        Chunk(
                            agent_id=agent_id,
                            source_id=source.id,
                            domain_key=finding.domain_key,
                            text=text,
                            content_hash=digest,
                            embedding=vector,
                            embedding_model=self._embeddings.model,
                        )
                    )
                    added_here += 1
                chunks_added += added_here
                stored.append(
                    StoredSource(
                        id=source.id,
                        url=source.url,
                        title=source.title,
                        source_type=source.source_type,
                        domain_key=source.domain_key,
                        retrieved_at=source.retrieved_at,
                        is_new=is_new,
                        chunk_count=added_here,
                    )
                )
        return AddResult(sources=stored, duplicate_findings=duplicates, chunks_added=chunks_added)

    async def search(
        self,
        agent_id: uuid.UUID,
        query: str,
        *,
        k: int = 6,
        domain_key: str | None = None,
        min_score: float = 0.0,
    ) -> list[KnowledgeHit]:
        [vector] = await self._embeddings.embed([query], "query")
        distance = Chunk.embedding.cosine_distance(vector)
        stmt = (
            select(Chunk, Source, distance.label("distance"))
            .join(Source, Source.id == Chunk.source_id)
            .where(
                Chunk.agent_id == agent_id,
                Chunk.embedding_model == self._embeddings.model,
            )
            .order_by(distance)
            .limit(k)
        )
        if domain_key:
            stmt = stmt.where(Chunk.domain_key == domain_key)
        async with self._sessions() as session:
            rows = (await session.execute(stmt)).all()
        hits = [
            KnowledgeHit(
                chunk_id=chunk.id,
                source_id=source.id,
                url=source.url,
                title=source.title,
                source_type=source.source_type,
                domain_key=chunk.domain_key,
                text=chunk.text,
                score=round(1.0 - float(dist), 4),
                retrieved_at=source.retrieved_at,
            )
            for chunk, source, dist in rows
        ]
        return [h for h in hits if h.score >= min_score]

    async def chunk_counts(self, agent_id: uuid.UUID) -> Counter[str]:
        async with self._sessions() as session:
            rows = await session.execute(
                select(Chunk.domain_key, func.count())
                .where(Chunk.agent_id == agent_id)
                .group_by(Chunk.domain_key)
            )
            return Counter({str(domain): int(count) for domain, count in rows.all()})

    async def delete_source(self, agent_id: uuid.UUID, source_id: uuid.UUID) -> bool:
        async with transaction(self._sessions) as session:
            result = await session.execute(
                delete(Source).where(Source.agent_id == agent_id, Source.id == source_id)
            )
            return bool(result.rowcount)  # type: ignore[attr-defined]
