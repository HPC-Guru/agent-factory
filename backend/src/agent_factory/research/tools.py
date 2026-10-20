"""Pluggable research tools, one per source type.

A tool turns a ResearchTask into raw sources plus a list of per-URL failures. Failures never
raise out of `run`: a blocked or broken source type is reported so the Factory can record a
research gap and carry on.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from agent_factory.errors import (
    AgentFactoryError,
    ExtractionError,
    GapReason,
    ProviderError,
)
from agent_factory.logs import get_logger
from agent_factory.providers.extract import youtube_video_id
from agent_factory.providers.protocols import (
    ExtractedDocument,
    Extractor,
    SearchProvider,
    SearchResult,
    TranscriptProvider,
)
from agent_factory.research.fetcher import host_of, is_blocked_domain
from agent_factory.schemas.persona import SourceType
from agent_factory.schemas.research import ResearchTask

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class RawSource:
    url: str
    title: str
    source_type: SourceType
    text: str
    fetched_at: datetime


@dataclass(frozen=True, slots=True)
class SourceFailure:
    url: str
    reason: GapReason
    detail: str


@dataclass
class ToolOutcome:
    sources: list[RawSource] = field(default_factory=list)
    failures: list[SourceFailure] = field(default_factory=list)
    searched: bool = True


class ResearchTool(Protocol):
    source_type: SourceType

    async def run(
        self,
        task: ResearchTask,
        *,
        max_results: int,
        blocked_domains: tuple[str, ...],
        skip_urls: frozenset[str],
    ) -> ToolOutcome: ...


def _is_pdf_url(url: str) -> bool:
    return url.lower().split("?", 1)[0].endswith(".pdf")


class _SearchAndExtract:
    """Shared implementation: search, filter candidates, extract concurrently."""

    source_type: SourceType = SourceType.WEB
    category: str = "general"

    def __init__(self, search: SearchProvider, extractor: Extractor, *, concurrency: int = 4) -> None:
        self._search = search
        self._extractor = extractor
        self._concurrency = concurrency

    def query_for(self, task: ResearchTask) -> str:
        return task.query

    def accept(self, result: SearchResult) -> bool:
        return not _is_pdf_url(result.url) and youtube_video_id(result.url) is None

    def accept_document(self, document: ExtractedDocument) -> bool:
        return True

    async def fetch(self, url: str, blocked: tuple[str, ...]) -> ExtractedDocument:
        return await self._extractor.extract(url, blocked_domains=blocked)

    async def run(
        self,
        task: ResearchTask,
        *,
        max_results: int,
        blocked_domains: tuple[str, ...],
        skip_urls: frozenset[str],
    ) -> ToolOutcome:
        outcome = ToolOutcome()
        try:
            results = await self._search.search(
                self.query_for(task),
                max_results=max_results * 3,
                category="videos" if self.category == "videos" else "general",
            )
        except (ProviderError, AgentFactoryError) as exc:
            log.warning("research_search_failed", query=task.query, error=str(exc))
            outcome.searched = False
            outcome.failures.append(SourceFailure("", GapReason.PROVIDER_FAILED, str(exc)))
            return outcome

        candidates = [
            r
            for r in results
            if self.accept(r)
            and r.url not in skip_urls
            and not is_blocked_domain(host_of(r.url), blocked_domains)
        ][:max_results]
        semaphore = asyncio.Semaphore(self._concurrency)

        async def one(result: SearchResult) -> RawSource | SourceFailure | None:
            async with semaphore:
                try:
                    document = await self.fetch(result.url, blocked_domains)
                except ExtractionError as exc:
                    return SourceFailure(result.url, exc.reason, exc.detail)
                except ProviderError as exc:
                    return SourceFailure(result.url, GapReason.PROVIDER_FAILED, str(exc))
            if not self.accept_document(document):
                return None
            return RawSource(
                url=document.final_url or result.url,
                title=document.title or result.title or result.url,
                source_type=self.source_type,
                text=document.text,
                fetched_at=document.fetched_at,
            )

        for item in await asyncio.gather(*(one(r) for r in candidates)):
            if isinstance(item, RawSource):
                outcome.sources.append(item)
            elif isinstance(item, SourceFailure):
                outcome.failures.append(item)
        return outcome


class WebResearchTool(_SearchAndExtract):
    source_type = SourceType.WEB


class DocsResearchTool(_SearchAndExtract):
    """Official documentation, standards bodies, manuals, and how-to guides."""

    source_type = SourceType.DOCS

    def query_for(self, task: ResearchTask) -> str:
        return f"{task.query} official documentation OR standard OR guide OR handbook"


class PdfResearchTool(_SearchAndExtract):
    """Manuals, SOPs, and reference PDFs."""

    source_type = SourceType.PDF

    def query_for(self, task: ResearchTask) -> str:
        return f"{task.query} filetype:pdf manual OR SOP OR procedure OR guideline"

    def accept(self, result: SearchResult) -> bool:
        return _is_pdf_url(result.url)

    def accept_document(self, document: ExtractedDocument) -> bool:
        return document.content_type == "application/pdf"


class YouTubeResearchTool(_SearchAndExtract):
    """Public YouTube captions. Frequently blocked from cloud IPs; failures become gaps."""

    source_type = SourceType.YOUTUBE
    category = "videos"

    def __init__(
        self,
        search: SearchProvider,
        extractor: Extractor,
        transcripts: TranscriptProvider,
        *,
        concurrency: int = 2,
    ) -> None:
        super().__init__(search, extractor, concurrency=concurrency)
        self._transcripts = transcripts

    def accept(self, result: SearchResult) -> bool:
        return youtube_video_id(result.url) is not None

    async def fetch(self, url: str, blocked: tuple[str, ...]) -> ExtractedDocument:
        return await self._transcripts.transcript(url)


def build_research_tools(
    search: SearchProvider,
    extractor: Extractor,
    transcripts: TranscriptProvider,
    *,
    concurrency: int,
    enable_youtube: bool,
) -> dict[SourceType, ResearchTool]:
    tools: dict[SourceType, ResearchTool] = {
        SourceType.WEB: WebResearchTool(search, extractor, concurrency=concurrency),
        SourceType.DOCS: DocsResearchTool(search, extractor, concurrency=concurrency),
        SourceType.PDF: PdfResearchTool(search, extractor, concurrency=concurrency),
    }
    if enable_youtube:
        tools[SourceType.YOUTUBE] = YouTubeResearchTool(search, extractor, transcripts)
    return tools
