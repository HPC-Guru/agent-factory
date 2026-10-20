"""Search providers (SearXNG, Tavily)."""

from __future__ import annotations

from typing import Any, Literal

import httpx

from agent_factory.providers.protocols import SearchResult
from agent_factory.resilience import ResilientCaller, raise_for_status


def _dedupe(results: list[SearchResult], limit: int) -> list[SearchResult]:
    seen: set[str] = set()
    unique: list[SearchResult] = []
    for result in results:
        key = result.url.split("#", 1)[0].rstrip("/")
        if key in seen or not result.url.startswith(("http://", "https://")):
            continue
        seen.add(key)
        unique.append(result)
        if len(unique) >= limit:
            break
    return unique


class SearxngSearch:
    name = "searxng"

    def __init__(self, client: httpx.AsyncClient, base_url: str, caller: ResilientCaller) -> None:
        self._client = client
        self._base_url = base_url.rstrip("/")
        self._call = caller

    async def search(
        self, query: str, *, max_results: int, category: Literal["general", "videos"] = "general"
    ) -> list[SearchResult]:
        params = {"q": query, "format": "json", "categories": category, "pageno": "1"}

        async def send() -> list[SearchResult]:
            response = await self._client.get(f"{self._base_url}/search", params=params)
            raise_for_status(self.name, response)
            items: list[dict[str, Any]] = response.json().get("results") or []
            results = [
                SearchResult(
                    url=str(item.get("url", "")),
                    title=str(item.get("title", "")).strip(),
                    snippet=str(item.get("content", "")).strip(),
                    engine=str(item.get("engine", "")),
                )
                for item in items
            ]
            return _dedupe(results, max_results)

        return await self._call(send)


class TavilySearch:
    name = "tavily"

    def __init__(
        self, client: httpx.AsyncClient, *, base_url: str, api_key: str, caller: ResilientCaller
    ) -> None:
        self._client = client
        self._base_url = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self._call = caller

    async def search(
        self, query: str, *, max_results: int, category: Literal["general", "videos"] = "general"
    ) -> list[SearchResult]:
        effective_query = f"{query} site:youtube.com" if category == "videos" else query
        body = {"query": effective_query, "max_results": max_results, "search_depth": "basic"}

        async def send() -> list[SearchResult]:
            response = await self._client.post(f"{self._base_url}/search", json=body, headers=self._headers)
            raise_for_status(self.name, response)
            items: list[dict[str, Any]] = response.json().get("results") or []
            results = [
                SearchResult(
                    url=str(item.get("url", "")),
                    title=str(item.get("title", "")).strip(),
                    snippet=str(item.get("content", "")).strip(),
                    engine=self.name,
                )
                for item in items
            ]
            return _dedupe(results, max_results)

        return await self._call(send)
