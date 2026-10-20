"""Turn a source's notes into retrieval chunks with stable content hashes."""

from __future__ import annotations

import hashlib
import re

from agent_factory.schemas.research import SourceNotes

_WS_RE = re.compile(r"\s+")


def normalise(text: str) -> str:
    return _WS_RE.sub(" ", text).strip()


def content_hash(text: str) -> str:
    return hashlib.sha256(normalise(text).lower().encode("utf-8")).hexdigest()


def chunks_from_notes(notes: SourceNotes, *, max_chars: int) -> list[str]:
    """Summary first, then key points packed up to `max_chars`, then each excerpt as a quote."""
    chunks: list[str] = []
    if notes.summary.strip():
        chunks.append(normalise(notes.summary)[:max_chars])
    current: list[str] = []
    size = 0
    for point in notes.key_points:
        line = f"- {normalise(point)}"
        if current and size + len(line) + 1 > max_chars:
            chunks.append("\n".join(current))
            current, size = [], 0
        current.append(line[:max_chars])
        size += len(line) + 1
    if current:
        chunks.append("\n".join(current))
    for excerpt in notes.excerpts:
        chunks.append(f'Quote: "{normalise(excerpt)}"')
    return [c for c in chunks if c.strip()]
