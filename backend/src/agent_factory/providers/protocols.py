"""Provider protocols. Graph code depends on these, never on a vendor SDK or HTTP API."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, Protocol, runtime_checkable


@dataclass(frozen=True, slots=True)
class ChatMessage:
    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True, slots=True)
class LLMUsage:
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True, slots=True)
class LLMResponse:
    text: str
    usage: LLMUsage
    model: str


@runtime_checkable
class LLMProvider(Protocol):
    name: str

    async def complete(
        self,
        messages: list[ChatMessage],
        *,
        model: str,
        temperature: float = 0.2,
        max_tokens: int = 2048,
        json_schema: dict[str, Any] | None = None,
    ) -> LLMResponse:
        """Return the model's reply. With `json_schema`, the reply text is a JSON document."""
        ...


@runtime_checkable
class EmbeddingProvider(Protocol):
    name: str
    model: str

    async def embed(
        self, texts: list[str], kind: Literal["document", "query"] = "document"
    ) -> list[list[float]]: ...


@dataclass(frozen=True, slots=True)
class SearchResult:
    url: str
    title: str
    snippet: str
    engine: str = ""


@runtime_checkable
class SearchProvider(Protocol):
    name: str

    async def search(
        self, query: str, *, max_results: int, category: Literal["general", "videos"] = "general"
    ) -> list[SearchResult]: ...


@dataclass(frozen=True, slots=True)
class ExtractedDocument:
    url: str
    final_url: str
    title: str
    text: str
    content_type: str
    fetched_at: datetime


@runtime_checkable
class Extractor(Protocol):
    """Fetches and cleans one URL. Raises a typed ExtractionError subclass on failure."""

    name: str

    async def extract(self, url: str, *, blocked_domains: tuple[str, ...] = ()) -> ExtractedDocument: ...


@runtime_checkable
class TranscriptProvider(Protocol):
    name: str

    async def transcript(self, url: str) -> ExtractedDocument: ...
