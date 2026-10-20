"""Compliant HTTP fetching for research.

Every page the Factory reads goes through `CompliantFetcher`, which enforces:
- robots.txt (RFC 9309 semantics: 4xx → allowed, 5xx/unreachable → disallowed), including crawl-delay
- an honest User-Agent identifying Agent Factory
- per-domain rate limits shared across processes (Redis token bucket)
- no private-network targets (SSRF), no blocked domains, http(s) only
- a response size cap, manual redirect following with every hop re-checked
- typed errors for login walls, paywalls, and other access restrictions (never bypassed)
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
import time
from collections.abc import Iterable
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx
from protego import Protego

from agent_factory.errors import (
    AccessRestrictedError,
    BlockedHostError,
    FetchError,
    RobotsDisallowedError,
    TransientProviderError,
    UnsupportedContentError,
)
from agent_factory.logs import get_logger
from agent_factory.resilience import RateLimiter, is_transient, with_retries

log = get_logger(__name__)

_ROBOTS_TTL_S = 3600.0
_MAX_REDIRECTS = 5
_RESTRICTED_STATUS = frozenset({401, 402, 403, 407, 451})


@dataclass(frozen=True, slots=True)
class FetchedResponse:
    url: str
    final_url: str
    status: int
    content_type: str
    charset: str | None
    body: bytes
    location: str | None = None


@dataclass(frozen=True, slots=True)
class _RobotsEntry:
    expires_at: float
    parser: Protego | None
    allow_all: bool


def host_of(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().rstrip(".")


def is_blocked_domain(host: str, blocked: Iterable[str]) -> bool:
    bare = host.removeprefix("www.")
    return any(bare == d or bare.endswith("." + d) for d in blocked)


def _is_public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


class CompliantFetcher:
    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        user_agent: str,
        limiter: RateLimiter | None,
        per_domain_per_minute: int,
        timeout_s: float,
        max_bytes: int,
        allow_private_hosts: bool,
        attempts: int = 3,
    ) -> None:
        self._client = client
        self.user_agent = user_agent
        self._limiter = limiter
        self._per_domain_per_minute = per_domain_per_minute
        self._timeout = httpx.Timeout(timeout_s)
        self._max_bytes = max_bytes
        self._allow_private = allow_private_hosts
        self._attempts = attempts
        self._robots: dict[str, _RobotsEntry] = {}
        self._robots_locks: dict[str, asyncio.Lock] = {}

    # ── Public API ───────────────────────────────────────────────────────────

    async def fetch(self, url: str, *, accept: str, blocked_domains: Iterable[str] = ()) -> FetchedResponse:
        blocked = tuple(blocked_domains)
        current = url
        for _ in range(_MAX_REDIRECTS + 1):
            await self.check_target(current, blocked)
            if not await self.allowed_by_robots(current):
                raise RobotsDisallowedError(current, "disallowed by robots.txt")
            await self._throttle(current)
            response = await self._get(current, accept=accept)
            if response.location is not None:
                current = urljoin(current, response.location)
                continue
            return FetchedResponse(
                url=url,
                final_url=current,
                status=response.status,
                content_type=response.content_type,
                charset=response.charset,
                body=response.body,
            )
        raise FetchError(url, "too many redirects")

    async def check_target(self, url: str, blocked_domains: Iterable[str] = ()) -> None:
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"}:
            raise BlockedHostError(url, f"scheme '{parts.scheme}' is not allowed")
        host = host_of(url)
        if not host:
            raise BlockedHostError(url, "URL has no host")
        if is_blocked_domain(host, blocked_domains):
            raise BlockedHostError(url, f"domain '{host}' is blocked by guardrails")
        if self._allow_private:
            return
        port = parts.port or (443 if parts.scheme == "https" else 80)
        try:
            infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise FetchError(url, f"DNS resolution failed: {exc}") from exc
        for info in infos:
            address = str(info[4][0])
            ip = ipaddress.ip_address(address.split("%", 1)[0])
            if not _is_public_ip(ip):
                raise BlockedHostError(url, f"'{host}' resolves to non-public address {ip}")

    async def allowed_by_robots(self, url: str) -> bool:
        entry = await self._robots_entry(url)
        if entry.allow_all:
            return True
        if entry.parser is None:
            return False
        return bool(entry.parser.can_fetch(url, self.user_agent))

    # ── Internals ────────────────────────────────────────────────────────────

    async def _throttle(self, url: str) -> None:
        if self._limiter is None:
            return
        entry = await self._robots_entry(url)
        per_minute = self._per_domain_per_minute
        if entry.parser is not None:
            delay = entry.parser.crawl_delay(self.user_agent)
            if delay:
                per_minute = max(1, min(per_minute, int(60 / float(delay))))
        await self._limiter.acquire(f"domain:{host_of(url)}", per_minute=per_minute)

    async def _robots_entry(self, url: str) -> _RobotsEntry:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}".lower()
        cached = self._robots.get(origin)
        if cached and cached.expires_at > time.monotonic():
            return cached
        lock = self._robots_locks.setdefault(origin, asyncio.Lock())
        async with lock:
            cached = self._robots.get(origin)
            if cached and cached.expires_at > time.monotonic():
                return cached
            entry = await self._load_robots(origin)
            self._robots[origin] = entry
            return entry

    async def _load_robots(self, origin: str) -> _RobotsEntry:
        expires = time.monotonic() + _ROBOTS_TTL_S
        robots_url = f"{origin}/robots.txt"
        try:
            current = robots_url
            for _ in range(3):
                await self.check_target(current)
                response = await self._get(current, accept="text/plain")
                if response.location is not None:
                    current = urljoin(current, response.location)
                    continue
                break
            else:
                return _RobotsEntry(expires, None, allow_all=True)
        except (FetchError, BlockedHostError, TransientProviderError, httpx.HTTPError) as exc:
            log.info("robots_unreachable", origin=origin, error=str(exc))
            return _RobotsEntry(expires, None, allow_all=False)
        if 400 <= response.status < 500:
            return _RobotsEntry(expires, None, allow_all=True)
        if response.status >= 500:
            return _RobotsEntry(expires, None, allow_all=False)
        text = response.body.decode(response.charset or "utf-8", errors="replace")
        return _RobotsEntry(expires, Protego.parse(text), allow_all=False)

    async def _get(self, url: str, *, accept: str) -> FetchedResponse:
        headers = {"User-Agent": self.user_agent, "Accept": accept}

        async def attempt() -> FetchedResponse:
            async with self._client.stream(
                "GET", url, headers=headers, timeout=self._timeout, follow_redirects=False
            ) as response:
                status = response.status_code
                if status in {301, 302, 303, 307, 308}:
                    location = response.headers.get("location", "")
                    if not location:
                        raise FetchError(url, "redirect without Location")
                    return FetchedResponse(url, url, status, "", None, b"", location=location)
                if status in _RESTRICTED_STATUS:
                    raise AccessRestrictedError(url, f"HTTP {status}")
                if status == 429 or status >= 500:
                    raise TransientProviderError(host_of(url), f"HTTP {status}")
                if status >= 400 and not url.endswith("/robots.txt"):
                    raise FetchError(url, f"HTTP {status}")
                declared = int(response.headers.get("content-length") or 0)
                if declared > self._max_bytes:
                    raise UnsupportedContentError(url, f"response too large ({declared} bytes)")
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > self._max_bytes:
                        raise UnsupportedContentError(url, "response exceeds size limit")
                content_type = response.headers.get("content-type", "")
                mime = content_type.split(";", 1)[0].strip().lower()
                return FetchedResponse(url, url, status, mime, response.charset_encoding, bytes(body))

        try:
            return await with_retries(attempt, attempts=self._attempts)
        except httpx.HTTPError as exc:
            if is_transient(exc):
                raise FetchError(url, f"network error: {exc.__class__.__name__}") from exc
            raise FetchError(url, str(exc)) from exc
        except TransientProviderError as exc:
            raise FetchError(url, str(exc)) from exc
