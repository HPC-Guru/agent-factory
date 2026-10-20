"""Embedding providers (Ollama, Voyage)."""

from __future__ import annotations

from typing import Any, Literal

import httpx

from agent_factory.errors import ProviderError
from agent_factory.resilience import ResilientCaller, raise_for_status

EmbedKind = Literal["document", "query"]

# nomic-embed-text was trained with task prefixes; retrieval quality drops noticeably without them.
_NOMIC_PREFIX: dict[EmbedKind, str] = {"document": "search_document: ", "query": "search_query: "}


class OllamaEmbeddings:
    name = "ollama"

    def __init__(self, client: httpx.AsyncClient, base_url: str, model: str, caller: ResilientCaller) -> None:
        self._client = client
        self._base_url = base_url.rstrip("/")
        self.model = model
        self._call = caller

    async def embed(self, texts: list[str], kind: EmbedKind = "document") -> list[list[float]]:
        if not texts:
            return []
        prefix = _NOMIC_PREFIX[kind] if "nomic" in self.model else ""
        body = {"model": self.model, "input": [prefix + t for t in texts]}

        async def send() -> list[list[float]]:
            response = await self._client.post(f"{self._base_url}/api/embed", json=body)
            raise_for_status(self.name, response)
            vectors = response.json().get("embeddings")
            return _validate_vectors(self.name, vectors, len(texts))

        return await self._call(send)


class VoyageEmbeddings:
    name = "voyage"

    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        base_url: str,
        api_key: str,
        model: str,
        caller: ResilientCaller,
    ) -> None:
        self._client = client
        self._base_url = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self.model = model
        self._call = caller

    async def embed(self, texts: list[str], kind: EmbedKind = "document") -> list[list[float]]:
        if not texts:
            return []
        body = {"input": texts, "model": self.model, "input_type": kind}

        async def send() -> list[list[float]]:
            response = await self._client.post(
                f"{self._base_url}/v1/embeddings", json=body, headers=self._headers
            )
            raise_for_status(self.name, response)
            data = response.json().get("data") or []
            vectors = [item.get("embedding") for item in sorted(data, key=lambda d: d["index"])]
            return _validate_vectors(self.name, vectors, len(texts))

        return await self._call(send)


def _validate_vectors(provider: str, vectors: Any, expected: int) -> list[list[float]]:
    if not isinstance(vectors, list) or len(vectors) != expected:
        raise ProviderError(provider, f"expected {expected} embeddings")
    result: list[list[float]] = []
    for vector in vectors:
        if not isinstance(vector, list) or not vector:
            raise ProviderError(provider, "malformed embedding vector")
        result.append([float(x) for x in vector])
    return result
