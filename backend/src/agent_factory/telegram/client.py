"""Minimal async Telegram Bot API client (https://core.telegram.org/bots/api)."""

from __future__ import annotations

from typing import Any

import httpx

from agent_factory.errors import ProviderError
from agent_factory.notify import Button
from agent_factory.resilience import ResilientCaller


def inline_keyboard(rows: list[list[Button]]) -> dict[str, Any]:
    return {
        "inline_keyboard": [
            [{"text": b.text, "callback_data": b.callback_data[:64]} for b in row] for row in rows
        ]
    }


class TelegramClient:
    name = "telegram"

    def __init__(
        self, http: httpx.AsyncClient, *, token: str, base_url: str, caller: ResilientCaller
    ) -> None:
        self._http = http
        # The token is part of the URL path; httpx request logging is disabled for this reason.
        self._base = f"{base_url.rstrip('/')}/bot{token}"
        self._call = caller

    async def call(self, method: str, payload: dict[str, Any], *, request_timeout_s: float = 30.0) -> Any:
        async def send() -> Any:
            response = await self._http.post(
                f"{self._base}/{method}", json=payload, timeout=request_timeout_s
            )
            if response.status_code in {429} or response.status_code >= 500:
                response.raise_for_status()
            data = response.json()
            if not data.get("ok"):
                raise ProviderError(self.name, f"{method}: {data.get('description', 'error')}")
            return data.get("result")

        try:
            return await self._call(send)
        except httpx.HTTPError as exc:
            raise ProviderError(self.name, f"{method}: {type(exc).__name__}") from exc

    async def get_me(self) -> dict[str, Any]:
        result: dict[str, Any] = await self.call("getMe", {})
        return result

    async def get_updates(self, offset: int | None, timeout_s: int = 25) -> list[dict[str, Any]]:
        payload: dict[str, Any] = {
            "timeout": timeout_s,
            "allowed_updates": ["message", "callback_query"],
        }
        if offset is not None:
            payload["offset"] = offset
        result: list[dict[str, Any]] = await self.call(
            "getUpdates", payload, request_timeout_s=timeout_s + 10
        )
        return result

    async def send_message(
        self,
        chat_id: int,
        text: str,
        *,
        buttons: list[list[Button]] | None = None,
        force_reply: bool = False,
    ) -> int:
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text[:4096],
            "link_preview_options": {"is_disabled": True},
        }
        if buttons:
            payload["reply_markup"] = inline_keyboard(buttons)
        elif force_reply:
            payload["reply_markup"] = {"force_reply": True, "input_field_placeholder": "Topic to study"}
        result = await self.call("sendMessage", payload)
        return int(result["message_id"])

    async def edit_message_text(self, chat_id: int, message_id: int, text: str) -> None:
        await self.call(
            "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": text[:4096]}
        )

    async def answer_callback_query(self, callback_query_id: str, text: str = "") -> None:
        await self.call("answerCallbackQuery", {"callback_query_id": callback_query_id, "text": text[:200]})

    async def set_webhook(self, url: str, secret_token: str) -> None:
        await self.call(
            "setWebhook",
            {
                "url": url,
                "secret_token": secret_token,
                "allowed_updates": ["message", "callback_query"],
                "drop_pending_updates": False,
            },
        )

    async def delete_webhook(self) -> None:
        await self.call("deleteWebhook", {"drop_pending_updates": False})

    async def set_my_commands(self, commands: list[tuple[str, str]]) -> None:
        await self.call(
            "setMyCommands",
            {"commands": [{"command": c, "description": d} for c, d in commands]},
        )
