"""Hard guardrails checked on every action, at every autonomy level. Not editable."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from agent_factory.errors import GuardrailViolationError
from agent_factory.research.fetcher import is_blocked_domain
from agent_factory.runtime.catalog import TOOL_CATALOG
from agent_factory.schemas.persona import Guardrails

_CREDENTIAL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\b(?:sk|pk|rk)[-_](?:live|test|ant|proj)?[-_]?[A-Za-z0-9]{16,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    re.compile(r"\bxox[abpr]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b"),  # Telegram bot token shape
    re.compile(r"(?i)\b(?:password|passwd|api[_ ]?key|secret|access[_ ]?token)\s*[:=]\s*\S{6,}"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]{20,}=*"),
)
_CARD_CANDIDATE = re.compile(r"\b(?:\d[ -]?){13,19}\b")


def _luhn_valid(digits: str) -> bool:
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char)
        if index % 2 == 1:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


def contains_payment_card(text: str) -> bool:
    for match in _CARD_CANDIDATE.finditer(text):
        digits = re.sub(r"\D", "", match.group())
        if 13 <= len(digits) <= 19 and _luhn_valid(digits):
            return True
    return False


def contains_credential(text: str) -> bool:
    return any(pattern.search(text) for pattern in _CREDENTIAL_PATTERNS)


def host_allowed(host: str, allowed: list[str]) -> bool:
    return is_blocked_domain(host, allowed)  # same suffix-match semantics as the block list


def check_action(tool: str, args: dict[str, str], guardrails: Guardrails) -> None:
    """Raise GuardrailViolationError if this action may not run. Called right before execution."""
    if tool not in TOOL_CATALOG:
        raise GuardrailViolationError("tool_catalog", f"unknown tool '{tool}'")
    if tool not in guardrails.tool_allowlist:
        raise GuardrailViolationError("tool_allowlist", f"'{tool}' is not on this agent's allowlist")
    joined = "\n".join(args.values())
    if contains_credential(joined):
        raise GuardrailViolationError("no_credentials", "arguments appear to contain a credential")
    if contains_payment_card(joined):
        raise GuardrailViolationError("no_payment_data", "arguments appear to contain card data")
    if tool == "post_webhook":
        url = args.get("url", "")
        parts = urlsplit(url)
        if parts.scheme != "https":
            raise GuardrailViolationError("https_only", "webhooks must use https")
        host = (parts.hostname or "").lower()
        if not guardrails.allowed_action_hosts or not host_allowed(host, guardrails.allowed_action_hosts):
            raise GuardrailViolationError("allowed_action_hosts", f"'{host}' is not an allowed action host")
        if is_blocked_domain(host, guardrails.blocked_domains):
            raise GuardrailViolationError("blocked_domains", f"'{host}' is blocked")
    if tool == "read_page":
        host = (urlsplit(args.get("url", "")).hostname or "").lower()
        if is_blocked_domain(host, guardrails.blocked_domains):
            raise GuardrailViolationError("blocked_domains", f"'{host}' is blocked")
