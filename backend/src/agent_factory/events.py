"""Event bus: every event is persisted (for replay after reconnects) and published on Redis."""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any

from redis.asyncio import Redis
from sqlalchemy import select

from agent_factory.db.models import Event
from agent_factory.db.session import SessionFactory, transaction
from agent_factory.logs import get_logger
from agent_factory.schemas.events import EventType

log = get_logger(__name__)

GLOBAL_CHANNEL = "events:all"


def agent_channel(agent_id: uuid.UUID | str) -> str:
    return f"events:agent:{agent_id}"


def serialise_event(row: Event) -> dict[str, Any]:
    return {
        "id": row.id,
        "type": row.type,
        "agent_id": str(row.agent_id) if row.agent_id else None,
        "run_id": str(row.run_id) if row.run_id else None,
        "payload": row.payload,
        "created_at": row.created_at.isoformat(),
    }


def _json_default(value: object) -> str:
    if isinstance(value, uuid.UUID | datetime):
        return str(value) if isinstance(value, uuid.UUID) else value.isoformat()
    raise TypeError(f"not JSON serialisable: {type(value).__name__}")


class EventBus:
    def __init__(self, sessions: SessionFactory, redis: Redis) -> None:
        self._sessions = sessions
        self._redis = redis

    async def publish(
        self,
        event_type: EventType,
        *,
        agent_id: uuid.UUID | None,
        run_id: uuid.UUID | None = None,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        clean_payload = json.loads(json.dumps(payload or {}, default=_json_default))
        async with transaction(self._sessions) as session:
            row = Event(agent_id=agent_id, run_id=run_id, type=event_type.value, payload=clean_payload)
            session.add(row)
            await session.flush()
            message = serialise_event(row)
        encoded = json.dumps(message)
        try:
            if agent_id is not None:
                await self._redis.publish(agent_channel(agent_id), encoded)
            await self._redis.publish(GLOBAL_CHANNEL, encoded)
        except OSError as exc:
            # The event is persisted; subscribers will pick it up on replay.
            log.warning("event_publish_failed", event_type=event_type.value, error=str(exc))
        return message

    async def history(
        self,
        *,
        agent_id: uuid.UUID | None,
        after_id: int = 0,
        limit: int = 500,
        run_id: uuid.UUID | None = None,
    ) -> list[dict[str, Any]]:
        stmt = select(Event).where(Event.id > after_id).order_by(Event.id).limit(limit)
        if agent_id is not None:
            stmt = stmt.where(Event.agent_id == agent_id)
        if run_id is not None:
            stmt = stmt.where(Event.run_id == run_id)
        async with self._sessions() as session:
            rows = (await session.scalars(stmt)).all()
        return [serialise_event(row) for row in rows]

    async def stream(
        self,
        *,
        agent_id: uuid.UUID | None,
        after_id: int,
        heartbeat_s: float = 15.0,
    ) -> AsyncIterator[dict[str, Any] | None]:
        """Replay persisted events after `after_id`, then stream live ones.

        Yields None as a heartbeat so the HTTP layer can keep the connection alive. Subscribing
        before replaying closes the gap where an event could be published between the two.
        """
        channel = agent_channel(agent_id) if agent_id else GLOBAL_CHANNEL
        pubsub = self._redis.pubsub()
        await pubsub.subscribe(channel)
        try:
            last_id = after_id
            for event in await self.history(agent_id=agent_id, after_id=after_id):
                last_id = int(event["id"])
                yield event
            while True:
                message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=heartbeat_s)
                if message is None:
                    yield None
                    continue
                event = json.loads(message["data"])
                if int(event["id"]) <= last_id:
                    continue
                last_id = int(event["id"])
                yield event
        finally:
            try:
                await pubsub.unsubscribe(channel)
                await pubsub.reset()
            except (OSError, asyncio.CancelledError):
                log.debug("pubsub_close_failed", channel=channel)
