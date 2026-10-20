"""Outbound notifications to the human (Telegram today; the protocol allows other channels)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class Button:
    text: str
    callback_data: str


class Notifier(Protocol):
    async def notify(
        self,
        agent_id: uuid.UUID | None,
        text: str,
        *,
        buttons: list[list[Button]] | None = None,
        chat_id: int | None = None,
    ) -> list[tuple[int, int]]:
        """Send to `chat_id`, or to every linked chat. Returns (chat_id, message_id) pairs."""
        ...


class NullNotifier:
    """Used when no channel is configured. Notifications are still visible in the UI event feed."""

    async def notify(
        self,
        agent_id: uuid.UUID | None,
        text: str,
        *,
        buttons: list[list[Button]] | None = None,
        chat_id: int | None = None,
    ) -> list[tuple[int, int]]:
        del agent_id, text, buttons, chat_id
        return []
