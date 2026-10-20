"""Executes agent tools. Read-only tools return evidence; external tools act on the world."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

import httpx

from agent_factory.errors import (
    AgentFactoryError,
    ExtractionError,
    GuardrailViolationError,
    ProviderError,
)
from agent_factory.knowledge.store import KnowledgeStore
from agent_factory.notify import Notifier
from agent_factory.providers.registry import Providers
from agent_factory.research.fetcher import host_of, is_blocked_domain
from agent_factory.runtime.guardrails import check_action
from agent_factory.schemas.persona import Guardrails
from agent_factory.schemas.runtime import ActionOutcome


@dataclass(frozen=True, slots=True)
class EvidenceItem:
    origin: str  # "knowledge" | "web"
    url: str
    title: str
    text: str


@dataclass(frozen=True, slots=True)
class ToolResult:
    ok: bool
    summary: str
    evidence: tuple[EvidenceItem, ...] = ()


class ToolExecutor:
    def __init__(
        self,
        *,
        providers: Providers,
        knowledge: KnowledgeStore,
        notifier: Notifier,
        page_chars: int = 4000,
    ) -> None:
        self._providers = providers
        self._knowledge = knowledge
        self._notifier = notifier
        self._page_chars = page_chars

    async def knowledge_search(self, agent_id: uuid.UUID, query: str, k: int = 5) -> ToolResult:
        hits = await self._knowledge.search(agent_id, query, k=k, min_score=0.2)
        evidence = tuple(
            EvidenceItem(origin="knowledge", url=h.url, title=h.title, text=h.text) for h in hits
        )
        return ToolResult(True, f"{len(hits)} knowledge passages for “{query}”", evidence)

    async def web_search(self, query: str, *, blocked: tuple[str, ...], k: int = 4) -> ToolResult:
        try:
            results = await self._providers.search.search(query, max_results=k + len(blocked))
        except (ProviderError, AgentFactoryError) as exc:
            return ToolResult(False, f"web search failed: {exc}")
        kept = [r for r in results if not is_blocked_domain(host_of(r.url), blocked)][:k]
        evidence = tuple(
            EvidenceItem(origin="web", url=r.url, title=r.title, text=r.snippet) for r in kept if r.snippet
        )
        return ToolResult(True, f"{len(kept)} web results for “{query}”", evidence)

    async def read_page(self, url: str, *, blocked: tuple[str, ...]) -> ToolResult:
        try:
            document = await self._providers.extractor.extract(url, blocked_domains=blocked)
        except ExtractionError as exc:
            return ToolResult(False, f"could not read {url}: {exc.reason.value} ({exc.detail})")
        except ProviderError as exc:
            return ToolResult(False, f"could not read {url}: {exc}")
        return ToolResult(
            True,
            f"read {document.title or url}",
            (
                EvidenceItem(
                    origin="web",
                    url=document.final_url,
                    title=document.title,
                    text=document.text[: self._page_chars],
                ),
            ),
        )

    async def run_read_only(
        self, agent_id: uuid.UUID, tool: str, args: dict[str, str], guardrails: Guardrails
    ) -> ToolResult:
        try:
            check_action(tool, args, guardrails)
        except GuardrailViolationError as exc:
            return ToolResult(False, str(exc))
        blocked = tuple(guardrails.blocked_domains)
        if tool == "knowledge_search":
            return await self.knowledge_search(agent_id, args.get("query", "").strip())
        if tool == "web_search":
            return await self.web_search(args.get("query", "").strip(), blocked=blocked)
        if tool == "read_page":
            return await self.read_page(args.get("url", "").strip(), blocked=blocked)
        return ToolResult(False, f"'{tool}' is not a read-only tool")

    async def run_external(
        self, agent_id: uuid.UUID, tool: str, args: dict[str, str], guardrails: Guardrails
    ) -> ActionOutcome:
        try:
            check_action(tool, args, guardrails)
        except GuardrailViolationError as exc:
            return ActionOutcome(tool=tool, args=args, status="blocked", detail=str(exc))
        if tool == "send_telegram_message":
            text = args.get("text", "").strip()[:3500]
            if not text:
                return ActionOutcome(tool=tool, args=args, status="failed", detail="empty message")
            sent = await self._notifier.notify(agent_id, text)
            if not sent:
                return ActionOutcome(tool=tool, args=args, status="failed", detail="no linked Telegram chat")
            return ActionOutcome(
                tool=tool, args=args, status="executed", detail=f"sent to {len(sent)} chat(s)"
            )
        if tool == "post_webhook":
            url = args.get("url", "")
            try:
                await self._providers.fetcher.check_target(url, guardrails.blocked_domains)
                response = await self._providers.http.post(
                    url, json={"text": args.get("text", "")[:4000]}, timeout=15.0
                )
            except (ExtractionError, httpx.HTTPError) as exc:
                return ActionOutcome(tool=tool, args=args, status="failed", detail=str(exc)[:300])
            status = "executed" if response.is_success else "failed"
            return ActionOutcome(tool=tool, args=args, status=status, detail=f"HTTP {response.status_code}")
        return ActionOutcome(tool=tool, args=args, status="blocked", detail="not an external tool")
