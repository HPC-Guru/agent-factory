"""Compliant fetching and extraction: robots.txt, SSRF, walls, PDFs, typed errors, research tools."""

from __future__ import annotations

import httpx
import pytest
import respx

from agent_factory.errors import (
    AccessRestrictedError,
    BlockedHostError,
    EmptyContentError,
    GapReason,
    RobotsDisallowedError,
    TranscriptUnavailableError,
)
from agent_factory.providers.extract import BuiltinExtractor, youtube_video_id
from agent_factory.research.fetcher import CompliantFetcher
from agent_factory.research.tools import PdfResearchTool, WebResearchTool, YouTubeResearchTool
from agent_factory.schemas.persona import SourceType
from agent_factory.schemas.research import ResearchTask
from tests.fakes import BlockedTranscripts, FakeExtractor, FakeSearch

UA = "AgentFactoryBot/0.1 (+https://example.test)"
ARTICLE = (
    "<html><head><title>Reconciliation guide</title></head><body><article>"
    + "".join(
        f"<p>Step {i}: bank reconciliation compares the general ledger to the bank statement. "
        f"Investigate difference number {i}, document the adjustment, and keep evidence on file.</p>"
        for i in range(1, 6)
    )
    + "</article></body></html>"
)


def _fetcher(client: httpx.AsyncClient, *, allow_private: bool = True) -> CompliantFetcher:
    return CompliantFetcher(
        client,
        user_agent=UA,
        limiter=None,
        per_domain_per_minute=0,
        timeout_s=5,
        max_bytes=200_000,
        allow_private_hosts=allow_private,
        attempts=1,
    )


@respx.mock
async def test_extracts_article_and_respects_robots() -> None:
    respx.get("https://site.test/robots.txt").respond(
        200, text="User-agent: AgentFactoryBot\nDisallow: /private\n"
    )
    respx.get("https://site.test/guide").respond(200, html=ARTICLE)
    async with httpx.AsyncClient() as client:
        extractor = BuiltinExtractor(_fetcher(client))
        document = await extractor.extract("https://site.test/guide")
        assert document.title == "Reconciliation guide"
        assert "general ledger" in document.text
        with pytest.raises(RobotsDisallowedError):
            await extractor.extract("https://site.test/private/report")
    sent_ua = respx.calls.last.request.headers["user-agent"]
    assert sent_ua == UA


@respx.mock
async def test_robots_server_error_means_disallow_and_404_means_allow() -> None:
    respx.get("https://down.test/robots.txt").respond(503)
    respx.get("https://open.test/robots.txt").respond(404)
    async with httpx.AsyncClient() as client:
        fetcher = _fetcher(client)
        assert not await fetcher.allowed_by_robots("https://down.test/page")
        assert await fetcher.allowed_by_robots("https://open.test/page")


@respx.mock
async def test_login_walls_and_403s_are_access_restricted_never_bypassed() -> None:
    respx.get("https://paywall.test/robots.txt").respond(404)
    respx.get("https://paywall.test/a").respond(403)
    walled = "<html><body><p>Subscribe to continue reading this article.</p><form><input type='password'></form></body></html>"
    respx.get("https://paywall.test/b").respond(200, html=walled)
    async with httpx.AsyncClient() as client:
        extractor = BuiltinExtractor(_fetcher(client))
        with pytest.raises(AccessRestrictedError):
            await extractor.extract("https://paywall.test/a")
        with pytest.raises((AccessRestrictedError, EmptyContentError)):
            await extractor.extract("https://paywall.test/b")


async def test_private_network_targets_are_blocked() -> None:
    async with httpx.AsyncClient() as client:
        fetcher = _fetcher(client, allow_private=False)
        for url in (
            "http://127.0.0.1/admin",
            "http://169.254.169.254/latest/meta-data",
            "file:///etc/passwd",
        ):
            with pytest.raises(BlockedHostError):
                await fetcher.check_target(url)
        with pytest.raises(BlockedHostError, match="blocked by guardrails"):
            await fetcher.check_target("https://news.blocked.test/x", ["blocked.test"])


@respx.mock
async def test_redirects_are_rechecked_each_hop() -> None:
    respx.get("https://a.test/robots.txt").respond(404)
    respx.get("https://a.test/start").respond(302, headers={"Location": "https://b.test/end"})
    respx.get("https://b.test/robots.txt").respond(200, text="User-agent: *\nDisallow: /\n")
    async with httpx.AsyncClient() as client:
        with pytest.raises(RobotsDisallowedError):
            await _fetcher(client).fetch("https://a.test/start", accept="text/html")


def _minimal_pdf(text: str) -> bytes:
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


@respx.mock
async def test_pdf_manuals_are_extracted() -> None:
    sentence = "Standard operating procedure: reconcile all accounts on the first business day " * 4
    respx.get("https://docs.test/robots.txt").respond(404)
    respx.get("https://docs.test/manual.pdf").respond(
        200, content=_minimal_pdf(sentence), headers={"content-type": "application/pdf"}
    )
    async with httpx.AsyncClient() as client:
        document = await BuiltinExtractor(_fetcher(client)).extract("https://docs.test/manual.pdf")
    assert document.content_type == "application/pdf"
    assert "Standard operating procedure" in document.text


def test_youtube_ids() -> None:
    assert youtube_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10") == "dQw4w9WgXcQ"
    assert youtube_video_id("https://youtu.be/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert youtube_video_id("https://www.youtube.com/shorts/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert youtube_video_id("https://example.com/watch?v=dQw4w9WgXcQ") is None


async def test_research_tools_report_failures_instead_of_raising() -> None:
    search = FakeSearch()
    failing_url = "https://example.org/bank-reconciliation/1"
    extractor = FakeExtractor(failures={failing_url: RobotsDisallowedError(failing_url, "robots")})
    task = ResearchTask(
        domain_key="reconciliation", query="bank reconciliation", source_type=SourceType.WEB, iteration=1
    )
    outcome = await WebResearchTool(search, extractor).run(
        task, max_results=2, blocked_domains=(), skip_urls=frozenset()
    )
    assert len(outcome.sources) == 1
    assert outcome.failures[0].reason is GapReason.ROBOTS_DISALLOWED

    video = await YouTubeResearchTool(search, extractor, BlockedTranscripts()).run(
        task.model_copy(update={"source_type": SourceType.YOUTUBE}),
        max_results=1,
        blocked_domains=(),
        skip_urls=frozenset(),
    )
    assert not video.sources
    assert video.failures[0].reason is GapReason.TRANSCRIPT_UNAVAILABLE

    pdf = await PdfResearchTool(search, extractor).run(
        task.model_copy(update={"source_type": SourceType.PDF}),
        max_results=1,
        blocked_domains=(),
        skip_urls=frozenset(),
    )
    assert pdf.sources[0].source_type is SourceType.PDF
    assert "filetype:pdf" in search.queries[-1]


async def test_transcript_errors_are_typed() -> None:
    with pytest.raises(TranscriptUnavailableError):
        await BlockedTranscripts().transcript("https://youtu.be/dQw4w9WgXcQ")
