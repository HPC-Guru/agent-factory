"""Builds the Telegram client from settings (shared by the API process and the worker)."""

from __future__ import annotations

import httpx

from agent_factory.config import Settings
from agent_factory.providers.registry import breaker_for
from agent_factory.resilience import ResilientCaller
from agent_factory.telegram.client import TelegramClient


def build_telegram_client(settings: Settings, http: httpx.AsyncClient) -> TelegramClient | None:
    if not settings.telegram_enabled or settings.telegram_bot_token is None:
        return None
    return TelegramClient(
        http,
        token=settings.telegram_bot_token.get_secret_value().strip(),
        base_url=settings.telegram_api_base_url,
        caller=ResilientCaller(
            name="telegram",
            breaker=breaker_for(settings, "telegram"),
            limiter=None,
            per_minute=0,
            attempts=3,
        ),
    )
