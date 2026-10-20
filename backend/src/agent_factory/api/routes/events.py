"""Server-Sent Events: live research progress, task steps, statuses."""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Header, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select

from agent_factory.api.deps import ContainerDep, UserDep
from agent_factory.api.routes.agents import _owned
from agent_factory.api.schemas import EventOut
from agent_factory.db.models import Event

router = APIRouter(prefix="/api", tags=["events"])

_SSE_HEADERS = {
    "Cache-Control": "no-cache, no-transform",
    "X-Accel-Buffering": "no",
    "Connection": "keep-alive",
}


def _format(event: dict[str, object]) -> str:
    return f"id: {event['id']}\nevent: {event['type']}\ndata: {json.dumps(event)}\n\n"


async def _sse(request: Request, events: AsyncIterator[dict[str, object] | None]) -> AsyncIterator[str]:
    yield "retry: 3000\n\n"
    async for event in events:
        if await request.is_disconnected():
            break
        yield ": keep-alive\n\n" if event is None else _format(event)


def _cursor(after: int | None, last_event_id: str | None) -> int:
    if last_event_id and last_event_id.isdigit():
        return int(last_event_id)
    return after or 0


@router.get("/agents/{agent_id}/events", operation_id="streamAgentEvents", response_class=StreamingResponse)
async def agent_events(
    agent_id: str,
    request: Request,
    container: ContainerDep,
    user: UserDep,
    after: int | None = Query(default=None, ge=0),
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
) -> StreamingResponse:
    agent = await _owned(container, user, agent_id)
    stream = container.infra.events.stream(agent_id=agent.id, after_id=_cursor(after, last_event_id))
    return StreamingResponse(_sse(request, stream), media_type="text/event-stream", headers=_SSE_HEADERS)


@router.get(
    "/agents/{agent_id}/events/history", response_model=list[EventOut], operation_id="agentEventHistory"
)
async def agent_event_history(
    agent_id: str,
    container: ContainerDep,
    user: UserDep,
    after: int = Query(default=0, ge=0),
    limit: int = Query(default=500, ge=1, le=2000),
    run_id: uuid.UUID | None = Query(default=None),
) -> list[EventOut]:
    """Persisted events, oldest first; `run_id` narrows to one research or task run."""
    agent = await _owned(container, user, agent_id)
    rows = await container.infra.events.history(agent_id=agent.id, after_id=after, limit=limit, run_id=run_id)
    return [EventOut.model_validate(r) for r in rows]


@router.get("/events", operation_id="streamAllEvents", response_class=StreamingResponse)
async def all_events(
    request: Request,
    container: ContainerDep,
    _: UserDep,
    after: int | None = Query(default=None, ge=0),
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
) -> StreamingResponse:
    """Gallery-wide status stream. Starts from now unless a cursor is given."""
    cursor = _cursor(after, last_event_id) or await _latest_event_id(container)
    stream = container.infra.events.stream(agent_id=None, after_id=cursor)
    return StreamingResponse(_sse(request, stream), media_type="text/event-stream", headers=_SSE_HEADERS)


async def _latest_event_id(container: ContainerDep) -> int:
    async with container.infra.sessions() as session:
        return int(await session.scalar(select(func.coalesce(func.max(Event.id), 0))) or 0)
