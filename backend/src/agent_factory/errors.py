"""Typed error hierarchy.

Failures travel as exceptions, never as strings disguised as data. Extraction failures in
particular are typed so the Factory can record them as research gaps with a precise reason.
"""

from __future__ import annotations

from enum import StrEnum


class AgentFactoryError(Exception):
    """Base class for every error raised deliberately by this application."""


class ConfigError(AgentFactoryError):
    """A required setting is missing or inconsistent."""


# ── Providers ────────────────────────────────────────────────────────────────


class ProviderError(AgentFactoryError):
    def __init__(self, provider: str, message: str) -> None:
        super().__init__(f"{provider}: {message}")
        self.provider = provider


class TransientProviderError(ProviderError):
    """Retryable: rate limits, 5xx responses, timeouts, dropped connections."""


class CircuitOpenError(ProviderError):
    """The provider's circuit breaker is open; calls are refused until it cools down."""


class StructuredOutputError(ProviderError):
    """The model failed to produce output matching the requested schema after retries."""


# ── Research / extraction ────────────────────────────────────────────────────


class GapReason(StrEnum):
    ROBOTS_DISALLOWED = "robots_disallowed"
    ACCESS_RESTRICTED = "access_restricted"
    UNSUPPORTED_CONTENT = "unsupported_content"
    EMPTY_CONTENT = "empty_content"
    FETCH_FAILED = "fetch_failed"
    BLOCKED_HOST = "blocked_host"
    TRANSCRIPT_UNAVAILABLE = "transcript_unavailable"
    SOURCE_TYPE_DISABLED = "source_type_disabled"
    NO_RESULTS = "no_results"
    PROVIDER_FAILED = "provider_failed"
    LOW_COVERAGE = "low_coverage"
    UNSUPPORTED_CLAIM = "unsupported_claim"


class ExtractionError(AgentFactoryError):
    reason: GapReason = GapReason.FETCH_FAILED

    def __init__(self, url: str, detail: str) -> None:
        super().__init__(f"{self.reason.value}: {url}: {detail}")
        self.url = url
        self.detail = detail


class RobotsDisallowedError(ExtractionError):
    reason = GapReason.ROBOTS_DISALLOWED


class AccessRestrictedError(ExtractionError):
    """Login wall, paywall, or an HTTP 401/402/403. Never bypassed."""

    reason = GapReason.ACCESS_RESTRICTED


class UnsupportedContentError(ExtractionError):
    reason = GapReason.UNSUPPORTED_CONTENT


class EmptyContentError(ExtractionError):
    reason = GapReason.EMPTY_CONTENT


class FetchError(ExtractionError):
    reason = GapReason.FETCH_FAILED


class BlockedHostError(ExtractionError):
    """Private-network address, blocked domain, or a non-HTTP scheme."""

    reason = GapReason.BLOCKED_HOST


class TranscriptUnavailableError(ExtractionError):
    reason = GapReason.TRANSCRIPT_UNAVAILABLE


# ── Runtime ──────────────────────────────────────────────────────────────────


class BudgetExceededError(AgentFactoryError):
    def __init__(self, kind: str, used: float, limit: float) -> None:
        super().__init__(f"{kind} budget exceeded: used {used:g} of {limit:g}")
        self.kind = kind
        self.used = used
        self.limit = limit


class GuardrailViolationError(AgentFactoryError):
    def __init__(self, rule: str, detail: str) -> None:
        super().__init__(f"guardrail '{rule}' blocked the action: {detail}")
        self.rule = rule
        self.detail = detail


# ── Domain / API ─────────────────────────────────────────────────────────────


class NotFoundError(AgentFactoryError):
    def __init__(self, entity: str, key: object) -> None:
        super().__init__(f"{entity} not found: {key}")
        self.entity = entity
        self.key = key


class ConflictError(AgentFactoryError):
    """The request conflicts with current state (e.g. agent already studying)."""


class InvalidInputError(AgentFactoryError):
    """Input is well-formed but semantically invalid."""


class AuthError(AgentFactoryError):
    """Authentication failed or is required."""
