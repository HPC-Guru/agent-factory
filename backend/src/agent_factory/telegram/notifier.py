"""Telegram implementation of the Notifier protocol."""

from __future__ import annotations

import uuid

from sqlalchemy import select

from agent_factory.db.models import Agent, TelegramLink
from agent_factory.db.session import SessionFactory
from agent_factory.errors import ProviderError
from agent_factory.logs import get_logger
from agent_factory.notify import Button
from agent_factory.telegram.client import TelegramClient

log = get_logger(__name__)


class TelegramNotifier:
    def __init__(self, client: TelegramClient, sessions: SessionFactory) -> None:
        self._client = client
        self._sessions = sessions

    async def _chats_for(self, agent_id: uuid.UUID | None) -> list[int]:
        async with self._sessions() as session:
            stmt = select(TelegramLink.chat_id)
            if agent_id is not None:
                owner = await session.scalar(select(Agent.owner_id).where(Agent.id == agent_id))
                if owner is None:
                    return []
                stmt = stmt.where(TelegramLink.user_id == owner)
            return list(await session.scalars(stmt))

    async def notify(
        self,
        agent_id: uuid.UUID | None,
        text: str,
        *,
        buttons: list[list[Button]] | None = None,
        chat_id: int | None = None,
    ) -> list[tuple[int, int]]:
        targets = [chat_id] if chat_id is not None else await self._chats_for(agent_id)
        sent: list[tuple[int, int]] = []
        for target in targets:
            try:
                message_id = await self._client.send_message(target, text, buttons=buttons)
            except ProviderError as exc:
                # Delivery failures are logged per chat; the event feed still has the message.
                log.warning("telegram_send_failed", chat_id=target, error=str(exc))
                continue
            sent.append((target, message_id))
        return sent
