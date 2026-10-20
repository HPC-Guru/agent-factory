"""Deterministic upstreams for end-to-end tests: Ollama, SearXNG and a small fixture web.

The real API, worker, graphs, database and web console run unchanged against this service; only
the network edges are replaced. It speaks the same wire formats the production providers call:

    POST /api/chat     Ollama chat (structured output dispatched on the JSON schema `title`)
    POST /api/embed    Ollama embeddings
    GET  /search       SearXNG JSON search; results point back at /pages on this host
    GET  /pages/...    fixture HTML documents
    GET  /robots.txt   allows the Agent Factory user agent

Run with: python -m uvicorn tests.e2e_providers:app --host 0.0.0.0 --port 9000
The public base URL that search results link to comes from E2E_PROVIDERS_URL.
"""

from __future__ import annotations

import html
import json
import os
import re
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse

from agent_factory.providers.protocols import ChatMessage
from tests.fakes import DEFAULT_HANDLERS, FakeEmbeddings

BASE_URL = os.environ.get("E2E_PROVIDERS_URL", "http://e2e-providers:9000").rstrip("/")

_PAGE_TEXT = (
    "Bank reconciliation compares the general ledger with the bank statement for the same period. "
    "Every difference must be investigated, explained and documented before the books are closed. "
    "Small businesses should reconcile every bank and credit card account at least once a month. "
    "Supporting records such as receipts and statements should be kept for the retention period "
    "required by the tax authority. A reconciliation report lists outstanding deposits, "
    "uncleared cheques and any adjusting entries with the reason for each."
)

app = FastAPI(title="Agent Factory E2E providers", docs_url=None, redoc_url=None)
_embeddings = FakeEmbeddings()


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:48] or "page"


@app.post("/api/chat")
async def chat(request: Request) -> JSONResponse:
    body: dict[str, Any] = await request.json()
    messages = [ChatMessage(role=m["role"], content=m["content"]) for m in body.get("messages", [])]
    schema = body.get("format")
    if isinstance(schema, dict):
        title = str(schema.get("title", ""))
        handler = DEFAULT_HANDLERS.get(title)
        if handler is None:
            return JSONResponse({"error": f"no fixture for schema {title!r}"}, status_code=400)
        result = handler(messages)
        content = result if isinstance(result, str) else json.dumps(result)
    else:
        content = "Reconcile the bank account monthly and document every difference."
    return JSONResponse(
        {
            "model": body.get("model", "e2e"),
            "message": {"role": "assistant", "content": content},
            "done": True,
            "prompt_eval_count": 120,
            "eval_count": 60,
        }
    )


@app.get("/api/tags")
async def tags() -> dict[str, list[dict[str, str]]]:
    """Ollama's model list, which the Settings screen probes for health."""
    return {"models": [{"name": "e2e-chat"}, {"name": "e2e-embed"}]}


@app.post("/api/embed")
async def embed(request: Request) -> JSONResponse:
    body: dict[str, Any] = await request.json()
    raw = body.get("input", [])
    texts = [raw] if isinstance(raw, str) else [str(t) for t in raw]
    return JSONResponse({"model": body.get("model", "e2e"), "embeddings": await _embeddings.embed(texts)})


@app.get("/search")
async def search(q: str = "", categories: str = "general") -> JSONResponse:
    if categories == "videos" or "filetype:pdf" in q:
        return JSONResponse({"query": q, "results": []})
    slug = _slug(q)
    results = [
        {
            "url": f"{BASE_URL}/pages/{slug}/{i}",
            "title": f"{q.title()} — practitioner guide {i}",
            "content": f"A practical guide to {q}.",
        }
        for i in (1, 2)
    ]
    return JSONResponse({"query": q, "results": results})


@app.get("/pages/{slug}/{index}", response_class=HTMLResponse)
async def page(slug: str, index: int) -> HTMLResponse:
    words = slug.replace("-", " ")
    topic, heading = html.escape(words), html.escape(words.title())  # escape last
    body = (
        f"<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        f"<title>{heading} guide {index}</title></head><body><main><article>"
        f"<h1>{heading}: guide {index}</h1>"
        f"<p>This guide covers {topic} for practitioners. {_PAGE_TEXT}</p>"
        f"<p>Section {index}: {_PAGE_TEXT}</p>"
        "</article></main></body></html>"
    )
    return HTMLResponse(body)


@app.get("/robots.txt", response_class=PlainTextResponse)
async def robots() -> str:
    return "User-agent: *\nAllow: /\n"


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}
