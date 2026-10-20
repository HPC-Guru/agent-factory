"""Content extractors: built-in (httpx + trafilatura + pypdf), Firecrawl, and YouTube transcripts."""

from __future__ import annotations

import asyncio
import io
import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import trafilatura
from pypdf import PdfReader
from pypdf.errors import PdfReadError
from requests import Session
from youtube_transcript_api import YouTubeTranscriptApi
from youtube_transcript_api._errors import CouldNotRetrieveTranscript, RequestBlocked

from agent_factory.errors import (
    AccessRestrictedError,
    EmptyContentError,
    FetchError,
    RobotsDisallowedError,
    TranscriptUnavailableError,
    UnsupportedContentError,
)
from agent_factory.providers.protocols import ExtractedDocument
from agent_factory.research.fetcher import CompliantFetcher
from agent_factory.resilience import ResilientCaller, raise_for_status

_MIN_TEXT_CHARS = 200
_PDF_MAX_PAGES = 60
_HTML_TYPES = frozenset({"text/html", "application/xhtml+xml"})
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_PASSWORD_INPUT_RE = re.compile(r"<input[^>]+type=[\"']?password", re.IGNORECASE)
_WALL_PHRASES = (
    "subscribe to continue",
    "sign in to continue",
    "log in to continue",
    "create a free account to continue",
    "this content is for subscribers",
    "to continue reading",
)


def _now() -> datetime:
    return datetime.now(UTC)


def _html_text(html: str) -> tuple[str, str]:
    text = trafilatura.extract(
        html, output_format="txt", include_comments=False, include_tables=True, favor_precision=True
    )
    meta = trafilatura.extract_metadata(html)
    title = (meta.title if meta is not None and meta.title else "") or ""
    if not title:
        match = _TITLE_RE.search(html)
        title = re.sub(r"\s+", " ", match.group(1)).strip() if match else ""
    return text or "", title


def _looks_walled(html: str, text: str) -> bool:
    lowered = text.lower()
    if any(phrase in lowered for phrase in _WALL_PHRASES) and len(text) < 2500:
        return True
    return bool(_PASSWORD_INPUT_RE.search(html)) and len(text) < 800


def _pdf_text(body: bytes) -> tuple[str, str]:
    reader = PdfReader(io.BytesIO(body))
    if reader.is_encrypted:
        raise PdfReadError("encrypted PDF")
    pages = []
    for page in reader.pages[:_PDF_MAX_PAGES]:
        pages.append(page.extract_text() or "")
    title = ""
    if reader.metadata is not None and reader.metadata.title:
        title = str(reader.metadata.title)
    return "\n".join(pages), title


class BuiltinExtractor:
    name = "builtin"

    def __init__(self, fetcher: CompliantFetcher) -> None:
        self._fetcher = fetcher

    async def extract(self, url: str, *, blocked_domains: tuple[str, ...] = ()) -> ExtractedDocument:
        response = await self._fetcher.fetch(
            url,
            accept="text/html,application/xhtml+xml,application/pdf;q=0.9,text/plain;q=0.8",
            blocked_domains=blocked_domains,
        )
        mime = response.content_type
        is_pdf = mime == "application/pdf" or response.body[:5] == b"%PDF-"
        if is_pdf:
            try:
                text, title = await asyncio.to_thread(_pdf_text, response.body)
            except (PdfReadError, ValueError) as exc:
                raise UnsupportedContentError(url, f"unreadable PDF: {exc}") from exc
            mime = "application/pdf"
        elif mime in _HTML_TYPES or (not mime and response.body.lstrip()[:1] == b"<"):
            html = response.body.decode(response.charset or "utf-8", errors="replace")
            text, title = await asyncio.to_thread(_html_text, html)
            if _looks_walled(html, text):
                raise AccessRestrictedError(url, "login wall or paywall detected")
        elif mime.startswith("text/"):
            text = response.body.decode(response.charset or "utf-8", errors="replace")
            title = ""
        else:
            raise UnsupportedContentError(url, f"content type '{mime}' is not supported")

        text = re.sub(r"[ \t]+", " ", text).strip()
        if len(text) < _MIN_TEXT_CHARS:
            raise EmptyContentError(url, f"only {len(text)} characters of readable text")
        return ExtractedDocument(
            url=url,
            final_url=response.final_url,
            title=title.strip() or response.final_url,
            text=text,
            content_type=mime,
            fetched_at=_now(),
        )


class FirecrawlExtractor:
    """Firecrawl scrape API (v2). robots.txt and host checks still run locally first."""

    name = "firecrawl"

    def __init__(
        self,
        client: httpx.AsyncClient,
        fetcher: CompliantFetcher,
        *,
        base_url: str,
        api_key: str,
        caller: ResilientCaller,
    ) -> None:
        self._client = client
        self._fetcher = fetcher
        self._base_url = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self._call = caller

    async def extract(self, url: str, *, blocked_domains: tuple[str, ...] = ()) -> ExtractedDocument:
        await self._fetcher.check_target(url, blocked_domains)
        if not await self._fetcher.allowed_by_robots(url):
            raise RobotsDisallowedError(url, "disallowed by robots.txt")
        body = {"url": url, "formats": ["markdown"], "onlyMainContent": True}

        async def send() -> dict[str, Any]:
            response = await self._client.post(
                f"{self._base_url}/v2/scrape", json=body, headers=self._headers
            )
            raise_for_status(self.name, response)
            payload: dict[str, Any] = response.json()
            return payload

        try:
            payload = await self._call(send)
        except httpx.HTTPStatusError as exc:
            raise FetchError(url, f"firecrawl HTTP {exc.response.status_code}") from exc
        data = payload.get("data") or {}
        metadata = data.get("metadata") or {}
        status = int(metadata.get("statusCode") or 200)
        if status in {401, 402, 403, 451}:
            raise AccessRestrictedError(url, f"HTTP {status}")
        if status >= 400:
            raise FetchError(url, f"HTTP {status}")
        text = str(data.get("markdown") or "").strip()
        if len(text) < _MIN_TEXT_CHARS:
            raise EmptyContentError(url, f"only {len(text)} characters of readable text")
        return ExtractedDocument(
            url=url,
            final_url=str(metadata.get("sourceURL") or url),
            title=str(metadata.get("title") or url),
            text=text,
            content_type="text/markdown",
            fetched_at=_now(),
        )


_YT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


def youtube_video_id(url: str) -> str | None:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    candidate: str | None = None
    if host == "youtu.be":
        candidate = parts.path.lstrip("/").split("/", 1)[0]
    elif host in {"youtube.com", "music.youtube.com"}:
        if parts.path == "/watch":
            candidate = next(iter(parse_qs(parts.query).get("v", [])), None)
        elif parts.path.startswith(("/shorts/", "/embed/", "/live/")):
            candidate = parts.path.split("/")[2]
    if candidate and _YT_ID_RE.match(candidate):
        return candidate
    return None


class YouTubeTranscripts:
    """Public captions only. Blocked or missing transcripts raise TranscriptUnavailableError."""

    name = "youtube"

    def __init__(self, fetcher: CompliantFetcher, languages: tuple[str, ...] = ("en",)) -> None:
        self._fetcher = fetcher
        self._languages = languages

    async def transcript(self, url: str) -> ExtractedDocument:
        video_id = youtube_video_id(url)
        if video_id is None:
            raise UnsupportedContentError(url, "not a YouTube video URL")
        watch_url = f"https://www.youtube.com/watch?v={video_id}"
        if not await self._fetcher.allowed_by_robots(watch_url):
            raise RobotsDisallowedError(url, "disallowed by robots.txt")

        def fetch() -> str:
            session = Session()
            session.headers.update({"User-Agent": self._fetcher.user_agent})
            api = YouTubeTranscriptApi(http_client=session)
            fetched = api.fetch(video_id, languages=self._languages)
            return " ".join(snippet.text.replace("\n", " ") for snippet in fetched)

        try:
            text = await asyncio.to_thread(fetch)
        except RequestBlocked as exc:
            raise TranscriptUnavailableError(url, "YouTube blocked transcript requests from this IP") from exc
        except CouldNotRetrieveTranscript as exc:
            raise TranscriptUnavailableError(url, exc.__class__.__name__) from exc
        text = re.sub(r"\s+", " ", text).strip()
        if len(text) < _MIN_TEXT_CHARS:
            raise EmptyContentError(url, "transcript too short")
        return ExtractedDocument(
            url=url,
            final_url=watch_url,
            title="",
            text=text,
            content_type="text/transcript",
            fetched_at=_now(),
        )
