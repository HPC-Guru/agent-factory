"""Retries, circuit breakers, and Redis token-bucket rate limits for every external call."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

import httpx
from redis.asyncio import Redis
from tenacity import (
    AsyncRetrying,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential_jitter,
)

from agent_factory.errors import CircuitOpenError, TransientProviderError
from agent_factory.logs import get_logger

log = get_logger(__name__)

TRANSIENT_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504})


def is_transient(exc: BaseException) -> bool:
    """Only rate limits, server errors, timeouts, and dropped connections are retried."""
    if isinstance(exc, TransientProviderError):
        return True
    if isinstance(exc, httpx.TimeoutException | httpx.NetworkError | httpx.RemoteProtocolError):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in TRANSIENT_STATUS
    return False


def raise_for_status(provider: str, response: httpx.Response) -> None:
    """Translate HTTP errors: transient statuses become TransientProviderError."""
    if response.is_success:
        return
    detail = response.text[:300]
    if response.status_code in TRANSIENT_STATUS:
        raise TransientProviderError(provider, f"HTTP {response.status_code}: {detail}")
    response.raise_for_status()


async def with_retries[T](
    operation: Callable[[], Awaitable[T]],
    *,
    attempts: int,
    initial_wait_s: float = 0.5,
    max_wait_s: float = 20.0,
) -> T:
    retrying = AsyncRetrying(
        retry=retry_if_exception(is_transient),
        stop=stop_after_attempt(attempts),
        wait=wait_exponential_jitter(multiplier=initial_wait_s, max=max_wait_s),
        reraise=True,
    )
    async for attempt in retrying:
        with attempt:
            return await operation()
    raise RuntimeError("unreachable: AsyncRetrying exhausted without raising")  # pragma: no cover


@dataclass
class CircuitBreaker:
    """Per-provider, per-process breaker: opens after N consecutive failures, half-opens after a cooldown."""

    name: str
    failure_threshold: int
    reset_after_s: float
    _failures: int = 0
    _opened_at: float | None = None
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    @property
    def state(self) -> str:
        if self._opened_at is None:
            return "closed"
        if time.monotonic() - self._opened_at >= self.reset_after_s:
            return "half_open"
        return "open"

    async def call[T](self, operation: Callable[[], Awaitable[T]]) -> T:
        if self.state == "open":
            raise CircuitOpenError(self.name, "circuit open after repeated failures")
        try:
            result = await operation()
        except Exception as exc:
            if is_transient(exc):
                await self._record_failure()
            raise
        await self._record_success()
        return result

    async def _record_failure(self) -> None:
        async with self._lock:
            self._failures += 1
            if self._failures >= self.failure_threshold and self._opened_at is None:
                self._opened_at = time.monotonic()
                log.warning("circuit_opened", provider=self.name, failures=self._failures)
            elif self._opened_at is not None:
                # A failed half-open probe re-opens the circuit for another cooldown.
                self._opened_at = time.monotonic()

    async def _record_success(self) -> None:
        async with self._lock:
            if self._opened_at is not None:
                log.info("circuit_closed", provider=self.name)
            self._failures = 0
            self._opened_at = None


# Atomic token bucket: refills `rate` tokens per `period` seconds up to `capacity`.
# Returns the number of milliseconds to wait (0 if a token was taken).
_BUCKET_SCRIPT = """
local key = KEYS[1]
local capacity = tonumber(ARGV[1])
local refill_per_ms = tonumber(ARGV[2])
local now = tonumber(ARGV[3])
local bucket = redis.call('HMGET', key, 'tokens', 'ts')
local tokens = tonumber(bucket[1])
local ts = tonumber(bucket[2])
if tokens == nil then
  tokens = capacity
  ts = now
end
tokens = math.min(capacity, tokens + (now - ts) * refill_per_ms)
local wait = 0
if tokens >= 1 then
  tokens = tokens - 1
else
  wait = math.ceil((1 - tokens) / refill_per_ms)
end
redis.call('HSET', key, 'tokens', tokens, 'ts', now)
redis.call('PEXPIRE', key, math.ceil(capacity / refill_per_ms) + 1000)
return wait
"""


class RateLimiter:
    """Redis token bucket shared by every process (API and workers)."""

    def __init__(self, redis: Redis, *, prefix: str = "ratelimit") -> None:
        self._redis = redis
        self._prefix = prefix
        self._script = redis.register_script(_BUCKET_SCRIPT)

    async def acquire(self, key: str, *, per_minute: int, max_wait_s: float = 120.0) -> None:
        if per_minute <= 0:
            return
        capacity = max(1, per_minute // 6)  # small bursts, steady rate
        refill_per_ms = per_minute / 60_000
        deadline = time.monotonic() + max_wait_s
        while True:
            now_ms = int(time.time() * 1000)
            wait_ms = int(
                await self._script(keys=[f"{self._prefix}:{key}"], args=[capacity, refill_per_ms, now_ms])
            )
            if wait_ms <= 0:
                return
            if time.monotonic() + wait_ms / 1000 > deadline:
                raise TransientProviderError(key, "rate limit wait exceeded")
            await asyncio.sleep(wait_ms / 1000)


@dataclass
class ResilientCaller:
    """Composes breaker + rate limit + retries for one provider."""

    name: str
    breaker: CircuitBreaker
    limiter: RateLimiter | None
    per_minute: int
    attempts: int

    async def __call__[T](self, operation: Callable[[], Awaitable[T]]) -> T:
        async def guarded() -> T:
            if self.limiter is not None:
                await self.limiter.acquire(f"provider:{self.name}", per_minute=self.per_minute)
            return await self.breaker.call(operation)

        return await with_retries(guarded, attempts=self.attempts)
