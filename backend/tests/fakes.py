"""Deterministic fakes for providers: no network, schema-valid outputs, scriptable behaviour."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

import httpx

from agent_factory.errors import ExtractionError, TranscriptUnavailableError
from agent_factory.notify import Button
from agent_factory.providers.protocols import (
    ChatMessage,
    ExtractedDocument,
    LLMResponse,
    LLMUsage,
    SearchResult,
)
from agent_factory.providers.registry import Providers
from agent_factory.research.fetcher import CompliantFetcher

Handler = Callable[[list[ChatMessage]], dict[str, Any] | str]

_UNTRUSTED_RE = re.compile(r"<untrusted_content[^>]*>\n(.*?)\n</untrusted_content>", re.DOTALL)
_EVIDENCE_ID_RE = re.compile(r"\[(S\d+)\]")
_CLAIMS_RE = re.compile(r"^(\d+)\. (.+)$", re.MULTILINE)


def _last_user(messages: list[ChatMessage]) -> str:
    return next(m.content for m in reversed(messages) if m.role == "user")


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) > 20]


def default_research_plan(_: list[ChatMessage]) -> dict[str, Any]:
    return {
        "role_title": "Bookkeeper",
        "role_summary": "Keeps accurate financial records for a small business.",
        "core_tasks": ["Reconcile bank accounts", "Record transactions", "Prepare month-end reports"],
        "domains": [
            {
                "key": "reconciliation",
                "name": "Bank reconciliation",
                "description": "Matching ledger entries to bank statements",
                "queries": ["bank reconciliation procedure", "reconciliation checklist small business"],
                "priority": 1,
            },
            {
                "key": "standards",
                "name": "Standards and regulations",
                "description": "Record-keeping rules",
                "queries": ["record retention requirements small business"],
                "priority": 2,
            },
        ],
        "tools_of_the_trade": ["General ledger"],
        "quality_standards": ["Reconcile monthly"],
        "regulations": ["Record retention"],
        "common_failure_modes": ["Unreconciled differences"],
        "competitors": ["Large accounting firms"],
    }


def default_source_notes(messages: list[ChatMessage]) -> dict[str, Any]:
    match = _UNTRUSTED_RE.search(_last_user(messages))
    text = match.group(1) if match else ""
    sentences = _sentences(text)
    return {
        "relevant": bool(sentences),
        "summary": " ".join(sentences[:2]),
        "key_points": sentences[:4],
        "excerpts": [sentences[0][:200]] if sentences else [],
    }


def default_coverage(_: list[ChatMessage]) -> dict[str, Any]:
    return {"score": 0.9, "missing_topics": [], "follow_up_queries": []}


def default_persona_draft(messages: list[ChatMessage]) -> dict[str, Any]:
    ids = sorted(set(_EVIDENCE_ID_RE.findall(_last_user(messages))), key=lambda x: int(x[1:]))
    claims = [
        {"domain": "reconciliation", "statement": f"Fact supported by {cid}.", "citation_ids": [cid]}
        for cid in ids
    ]
    return {
        "role_summary": "A meticulous bookkeeper agent.",
        "system_prompt": "You are the agent. Work step by step, cite sources, and decline tax advice.",
        "tone": "Precise and calm.",
        "capabilities": ["Reconcile accounts", "Explain bookkeeping procedures"],
        "out_of_scope": ["Tax filing", "Legal advice"],
        "quality_standards": [{"statement": "Reconcile every month.", "citation_ids": ids[:1]}],
        "knowledge_summary": claims,
    }


def default_claim_support(messages: list[ChatMessage]) -> dict[str, Any]:
    claims = _CLAIMS_RE.findall(_last_user(messages).split("CITED EVIDENCE:")[0])
    return {
        "results": [
            {"index": int(i), "supported": "UNSUPPORTED" not in text, "rationale": "checked"}
            for i, text in claims
        ]
    }


def default_study_delta(messages: list[ChatMessage]) -> dict[str, Any]:
    ids = sorted(set(_EVIDENCE_ID_RE.findall(_last_user(messages))), key=lambda x: int(x[1:]))
    return {
        "learned_summary": "Learned new reconciliation details.",
        "new_knowledge": [
            {"domain": "reconciliation", "statement": f"New fact from {cid}.", "citation_ids": [cid]}
            for cid in ids
        ],
        "new_capabilities": ["Handle year-end close"],
        "new_quality_standards": [],
    }


def default_task_plan(messages: list[ChatMessage]) -> dict[str, Any]:
    request = _last_user(messages).split("REQUEST:")[-1].strip()
    in_scope = "out of scope" not in request.lower()
    return {
        "in_scope": in_scope,
        "out_of_scope_reason": "" if in_scope else "That request is not part of bookkeeping.",
        "goal": "Answer the bookkeeping question with sources.",
        "steps": ["Search knowledge", "Draft answer"],
        "needs_external_action": False,
    }


def default_act(_: list[ChatMessage]) -> dict[str, Any]:
    return {"thought": "Enough evidence.", "tool_calls": [], "ready_to_answer": True}


def default_draft(_: list[ChatMessage]) -> dict[str, Any]:
    return {"answer": "Reconcile the bank account monthly [E1].", "proposed_actions": []}


def default_extract_claims(_: list[ChatMessage]) -> dict[str, Any]:
    return {"claims": ["Bank accounts should be reconciled monthly."]}


def default_judge(_: list[ChatMessage]) -> dict[str, Any]:
    return {"label": "supported", "rationale": "Evidence states it.", "evidence_ids": ["E1"]}


def default_revision(_: list[ChatMessage]) -> dict[str, Any]:
    return {"answer": "Revised: reconcile monthly [E1]."}


_SKILL_SOURCE_RE = re.compile(r'<untrusted_content source="([A-Z]\d+) ')
_SKILL_TASK_RE = re.compile(r"TASK TO TURN INTO A SKILL: (.+)")


def default_skill_draft(messages: list[ChatMessage]) -> dict[str, Any]:
    prompt = _last_user(messages)
    ids = list(dict.fromkeys(_SKILL_SOURCE_RE.findall(prompt)))
    task_match = _SKILL_TASK_RE.search(prompt)
    task = task_match.group(1).strip() if task_match else "Do the task"
    words = re.sub(r"[^a-z0-9 ]+", "", task.lower()).split()
    gerund = (words[0].rstrip("e") + "ing") if words else "doing"
    name = "-".join([gerund, *words[1:4]]) or "doing-the-task"
    return {
        "name": name,
        "title": task,
        "description": f"Guides {task.lower()} step by step with cited checks. Use when asked to {task.lower()}.",
        "when_to_use": [f"Asked to {task.lower()}", "Month-end close"],
        "inputs": ["Bank statements", "General ledger export"],
        "steps": [
            {
                "title": "Gather the records",
                "detail": "Collect statements and the ledger.",
                "citation_ids": ids[:1],
            },
            {
                "title": "Match every line",
                "detail": "Match each line and investigate differences.",
                "citation_ids": [*ids[1:2], "S999"],
            },
            {
                "title": "Document the result",
                "detail": "Write up adjustments with reasons.",
                "citation_ids": [],
            },
        ],
        "quality_checks": ["Every difference has a reason", "Totals agree"],
        "escalate_when": ["A difference cannot be explained"],
        "out_of_scope": ["Filing taxes"],
        "example_request": f"Please {task.lower()} for March.",
        "example_outcome": "A reconciled statement with every difference explained.",
    }


DEFAULT_HANDLERS: dict[str, Handler] = {
    "SkillDraft": default_skill_draft,
    "ResearchPlan": default_research_plan,
    "SourceNotes": default_source_notes,
    "DomainCoverageJudgement": default_coverage,
    "PersonaDraft": default_persona_draft,
    "BatchClaimSupport": default_claim_support,
    "StudyDelta": default_study_delta,
    "TaskPlan": default_task_plan,
    "ActDecision": default_act,
    "Draft": default_draft,
    "ExtractedClaims": default_extract_claims,
    "ClaimJudgement": default_judge,
    "Revision": default_revision,
}


@dataclass
class FakeLLM:
    handlers: dict[str, Handler] = field(default_factory=dict)
    calls: list[tuple[str, list[ChatMessage]]] = field(default_factory=list)
    name: str = "fake"
    usage: LLMUsage = field(default_factory=lambda: LLMUsage(120, 60))

    async def complete(
        self,
        messages: list[ChatMessage],
        *,
        model: str,
        temperature: float = 0.2,
        max_tokens: int = 2048,
        json_schema: dict[str, Any] | None = None,
    ) -> LLMResponse:
        title = str((json_schema or {}).get("title", "text"))
        self.calls.append((title, messages))
        handler = self.handlers.get(title) or DEFAULT_HANDLERS.get(title)
        if handler is None:
            raise AssertionError(f"FakeLLM has no handler for {title}")
        result = handler(messages)
        text = result if isinstance(result, str) else json.dumps(result)
        return LLMResponse(text=text, usage=self.usage, model=model)

    def titles(self) -> list[str]:
        return [title for title, _ in self.calls]


class FakeEmbeddings:
    """Bag-of-words hashing: texts sharing words get similar vectors, so ranking is meaningful."""

    name = "fake"
    model = "fake-embed-256"

    async def embed(
        self, texts: list[str], kind: Literal["document", "query"] = "document"
    ) -> list[list[float]]:
        vectors = []
        for text in texts:
            vector = [0.0] * 256
            for word in re.findall(r"[a-z0-9]+", text.lower()):
                if len(word) < 3:
                    continue
                vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % 256] += 1.0
            norm = math.sqrt(sum(v * v for v in vector)) or 1.0
            vectors.append([v / norm for v in vector])
        return vectors


@dataclass
class FakeSearch:
    results: dict[str, list[SearchResult]] = field(default_factory=dict)
    queries: list[str] = field(default_factory=list)
    name: str = "fake-search"

    async def search(
        self, query: str, *, max_results: int, category: Literal["general", "videos"] = "general"
    ) -> list[SearchResult]:
        self.queries.append(query)
        for key, results in self.results.items():
            if key in query:
                return results[:max_results]
        slug = re.sub(r"[^a-z0-9]+", "-", query.lower()).strip("-")[:40]
        if category == "videos":
            return [
                SearchResult(url="https://www.youtube.com/watch?v=dQw4w9WgXcQ", title="Video", snippet="")
            ]
        if "filetype:pdf" in query:
            return [SearchResult(url=f"https://docs.example.org/{slug}.pdf", title="Manual", snippet="pdf")]
        return [
            SearchResult(
                url=f"https://example.org/{slug}/{i}", title=f"{query} guide {i}", snippet=f"About {query}"
            )
            for i in range(1, max_results + 1)
        ]


@dataclass
class FakeExtractor:
    failures: dict[str, ExtractionError] = field(default_factory=dict)
    pages: dict[str, str] = field(default_factory=dict)
    fetched: list[str] = field(default_factory=list)
    name: str = "fake-extract"

    async def extract(self, url: str, *, blocked_domains: tuple[str, ...] = ()) -> ExtractedDocument:
        self.fetched.append(url)
        if url in self.failures:
            raise self.failures[url]
        text = self.pages.get(url) or (
            f"Bank reconciliation compares the ledger with the bank statement for {url}. "
            "Differences must be investigated and documented before the books are closed. "
            "Small businesses should reconcile every account at least once a month. "
            "Keep supporting records for the period required by the tax authority."
        )
        content_type = "application/pdf" if url.endswith(".pdf") else "text/html"
        return ExtractedDocument(
            url=url,
            final_url=url,
            title=f"Page {url.rsplit('/', 1)[-1]}",
            text=text,
            content_type=content_type,
            fetched_at=datetime.now(UTC),
        )


class BlockedTranscripts:
    name = "fake-youtube"

    async def transcript(self, url: str) -> ExtractedDocument:
        raise TranscriptUnavailableError(url, "YouTube blocked transcript requests from this IP")


@dataclass
class RecordingNotifier:
    sent: list[dict[str, Any]] = field(default_factory=list)

    async def notify(
        self,
        agent_id: Any,
        text: str,
        *,
        buttons: list[list[Button]] | None = None,
        chat_id: int | None = None,
    ) -> list[tuple[int, int]]:
        self.sent.append({"agent_id": agent_id, "text": text, "buttons": buttons, "chat_id": chat_id})
        return [(chat_id or 1001, len(self.sent))]


@dataclass
class RecordingQueue:
    jobs: list[tuple[str, tuple[str, ...]]] = field(default_factory=list)

    async def enqueue(self, function: str, *args: str, job_id: str | None = None) -> None:
        self.jobs.append((function, args))

    def of(self, function: str) -> list[tuple[str, ...]]:
        return [args for name, args in self.jobs if name == function]


def make_providers(
    llm: FakeLLM | None = None,
    *,
    search: FakeSearch | None = None,
    extractor: FakeExtractor | None = None,
) -> Providers:
    http = httpx.AsyncClient()
    fetcher = CompliantFetcher(
        http,
        user_agent="AgentFactoryBot/test",
        limiter=None,
        per_domain_per_minute=0,
        timeout_s=5,
        max_bytes=1_000_000,
        allow_private_hosts=False,
    )
    return Providers(
        llm=llm or FakeLLM(),
        embeddings=FakeEmbeddings(),
        search=search or FakeSearch(),
        extractor=extractor or FakeExtractor(),
        transcripts=BlockedTranscripts(),
        fetcher=fetcher,
        research_model="fake-research",
        verifier_model="fake-verifier",
        agent_model="fake-agent",
        http=http,
    )
