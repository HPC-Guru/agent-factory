"""Telegram command channel.

Only chats linked from Settings (one-time code) are served. Everything else gets one reply
explaining how to link and is otherwise ignored. Polling and webhook delivery both end up in
`TelegramBot.handle_update`.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from agent_factory.audit import record_audit
from agent_factory.config import Settings
from agent_factory.db.models import Agent, TelegramLink, TelegramLinkCode
from agent_factory.db.session import transaction
from agent_factory.errors import AgentFactoryError, ConflictError, NotFoundError
from agent_factory.logs import get_logger
from agent_factory.notify import Button
from agent_factory.security import token_digest
from agent_factory.services import AgentOps
from agent_factory.telegram.client import TelegramClient

log = get_logger(__name__)

COMMANDS: list[tuple[str, str]] = [
    ("study", "Study a topic: /study <topic>"),
    ("refresh", "Run a full knowledge refresh"),
    ("status", "Show the active agent's status"),
    ("pause", "Pause the active agent (kill switch)"),
    ("resume", "Resume the active agent"),
    ("agents", "Choose which agent this chat controls"),
    ("link", "Link this chat: /link <code>"),
]

MAIN_KEYBOARD: list[list[Button]] = [
    [Button("📚 Study Topic", "study"), Button("🔄 Full Refresh", "refresh")],
    [Button("📊 Status", "status"), Button("⏸ Pause", "pause"), Button("▶️ Resume", "resume")],
]

_AWAIT_TOPIC_TTL_S = 600


class TelegramBot:
    def __init__(self, *, client: TelegramClient, ops: AgentOps, settings: Settings) -> None:
        self.client = client
        self.ops = ops
        self.settings = settings
        self._sessions = ops.infra.sessions
        self._redis = ops.infra.redis

    # ── Entry point ──────────────────────────────────────────────────────────

    async def handle_update(self, update: dict[str, Any]) -> None:
        try:
            if "callback_query" in update:
                await self._on_callback(update["callback_query"])
            elif "message" in update:
                await self._on_message(update["message"])
        except AgentFactoryError as exc:
            chat_id = _chat_id(update)
            log.info("telegram_command_rejected", error=str(exc))
            if chat_id is not None:
                await self.client.send_message(chat_id, f"⚠️ {exc}")

    # ── Messages ─────────────────────────────────────────────────────────────

    async def _on_message(self, message: dict[str, Any]) -> None:
        chat_id = int(message["chat"]["id"])
        text = str(message.get("text") or "").strip()
        if not text:
            return
        command, _, argument = text.partition(" ")
        command = command.split("@", 1)[0].lower()
        link = await self._link(chat_id)

        if command == "/link":
            await self._link_chat(chat_id, argument.strip(), message.get("chat", {}))
            return
        if link is None:
            await self.client.send_message(
                chat_id,
                "This chat isn't linked to Agent Factory. In the web console open Settings → "
                "Telegram, generate a code, then send /link <code> here.",
            )
            return

        if command in {"/start", "/help"}:
            await self._send_menu(chat_id, link)
            return
        if command == "/agents":
            await self._choose_agent(chat_id, link)
            return

        agent_id = await self._active_agent(chat_id, link)
        if agent_id is None:
            return
        actor = f"telegram:{chat_id}"

        if command == "/study":
            if argument.strip():
                await self._study(chat_id, agent_id, argument.strip(), actor)
            else:
                await self._ask_topic(chat_id)
            return
        if command == "/refresh":
            await self._study(chat_id, agent_id, None, actor)
            return
        if command == "/status":
            await self.client.send_message(
                chat_id, await self.ops.status_text(agent_id), buttons=MAIN_KEYBOARD
            )
            return
        if command == "/pause":
            agent = await self.ops.pause(agent_id, actor=actor)
            await self.client.send_message(chat_id, f"⏸ {agent.name} paused. Work stops at the next step.")
            return
        if command == "/resume":
            agent = await self.ops.resume(agent_id, actor=actor)
            await self.client.send_message(chat_id, f"▶️ {agent.name} resumed.")
            return
        if command.startswith("/"):
            await self.client.send_message(chat_id, "Unknown command. Try /help.")
            return

        if await self._redis.getdel(self._topic_key(chat_id)):
            await self._study(chat_id, agent_id, text, actor)
            return

        await self.ops.send_message(agent_id, text, actor=actor, channel="telegram", telegram_chat_id=chat_id)
        await self.client.send_message(chat_id, "🛠 On it. I'll reply here with a verified answer.")

    # ── Buttons ──────────────────────────────────────────────────────────────

    async def _on_callback(self, query: dict[str, Any]) -> None:
        data = str(query.get("data") or "")
        message = query.get("message") or {}
        chat_id = int((message.get("chat") or {}).get("id", 0))
        link = await self._link(chat_id) if chat_id else None
        if link is None:
            await self.client.answer_callback_query(str(query["id"]), "This chat isn't linked.")
            return
        actor = f"telegram:{chat_id}"

        if data.startswith("ap:"):
            _, approval_id, verdict = data.split(":", 2)
            approval = await self.ops.decide_approval(
                uuid.UUID(approval_id), approve=verdict == "y", actor=actor, channel="telegram"
            )
            label = "✅ Approved" if approval.status == "approved" else "❌ Rejected"
            await self.client.answer_callback_query(str(query["id"]), label)
            if message.get("message_id"):
                await self.client.edit_message_text(
                    chat_id, int(message["message_id"]), f"{approval.preview}\n\n{label}"
                )
            return
        if data.startswith("sel:"):
            name = await self._set_active(chat_id, uuid.UUID(data.removeprefix("sel:")))
            await self.client.answer_callback_query(str(query["id"]), f"Now controlling {name}")
            await self._send_menu(chat_id, await self._link(chat_id))
            return

        await self.client.answer_callback_query(str(query["id"]))
        if data == "agents_menu":
            await self._choose_agent(chat_id, link)
            return
        agent_id = await self._active_agent(chat_id, link)
        if agent_id is None:
            return
        if data == "study":
            await self._ask_topic(chat_id)
        elif data == "refresh":
            await self._study(chat_id, agent_id, None, actor)
        elif data == "status":
            await self.client.send_message(
                chat_id, await self.ops.status_text(agent_id), buttons=MAIN_KEYBOARD
            )
        elif data == "pause":
            agent = await self.ops.pause(agent_id, actor=actor)
            await self.client.send_message(chat_id, f"⏸ {agent.name} paused.")
        elif data == "resume":
            agent = await self.ops.resume(agent_id, actor=actor)
            await self.client.send_message(chat_id, f"▶️ {agent.name} resumed.")

    # ── Helpers ──────────────────────────────────────────────────────────────

    def _topic_key(self, chat_id: int) -> str:
        return f"telegram:await_topic:{chat_id}"

    async def _ask_topic(self, chat_id: int) -> None:
        await self._redis.set(self._topic_key(chat_id), "1", ex=_AWAIT_TOPIC_TTL_S)
        await self.client.send_message(
            chat_id, "📚 What should I study? Reply with a topic.", force_reply=True
        )

    async def _study(self, chat_id: int, agent_id: uuid.UUID, topic: str | None, actor: str) -> None:
        try:
            run = await self.ops.request_study(agent_id, topic=topic, actor=actor)
        except ConflictError as exc:
            await self.client.send_message(chat_id, f"⏳ {exc}")
            return
        what = f"“{run.topic}”" if run.topic else "a full knowledge refresh"
        await self.client.send_message(
            chat_id, f"📚 Studying {what}. I'll send a summary of what I learned, with sources."
        )

    async def _link(self, chat_id: int) -> TelegramLink | None:
        async with self._sessions() as session:
            return await session.scalar(select(TelegramLink).where(TelegramLink.chat_id == chat_id))

    async def _link_chat(self, chat_id: int, code: str, chat: dict[str, Any]) -> None:
        if not code:
            await self.client.send_message(
                chat_id, "Send /link <code> using the code from Settings → Telegram."
            )
            return
        digest = token_digest(self.settings.session_secret.get_secret_value(), code.strip().upper())
        now = datetime.now(UTC)
        async with transaction(self._sessions) as session:
            row = await session.get(TelegramLinkCode, digest, with_for_update=True)
            if row is None or row.used_at is not None or row.expires_at < now:
                await self.client.send_message(
                    chat_id, "That code is invalid or expired. Generate a new one in Settings."
                )
                return
            row.used_at = now
            existing = await session.scalar(select(TelegramLink).where(TelegramLink.chat_id == chat_id))
            if existing is None:
                title = str(chat.get("title") or chat.get("username") or chat.get("first_name") or "")
                session.add(TelegramLink(user_id=row.user_id, chat_id=chat_id, chat_title=title[:200]))
            record_audit(session, actor=f"telegram:{chat_id}", action="telegram.linked", target=str(chat_id))
        await self.client.send_message(chat_id, "🔗 Linked. This chat can now command your agents.")
        await self._send_menu(chat_id, await self._link(chat_id))

    async def _agents_for(self, link: TelegramLink) -> list[Agent]:
        async with self._sessions() as session:
            rows = await session.scalars(
                select(Agent)
                .where(Agent.owner_id == link.user_id, Agent.deleted_at.is_(None))
                .order_by(Agent.created_at)
            )
            return list(rows)

    async def _active_agent(self, chat_id: int, link: TelegramLink) -> uuid.UUID | None:
        agents = await self._agents_for(link)
        ids = {a.id for a in agents}
        if link.active_agent_id in ids:
            return link.active_agent_id
        if len(agents) == 1:
            await self._set_active(chat_id, agents[0].id)
            return agents[0].id
        if not agents:
            await self.client.send_message(chat_id, "You have no agents yet. Create one in the web console.")
            return None
        await self._choose_agent(chat_id, link)
        return None

    async def _choose_agent(self, chat_id: int, link: TelegramLink) -> None:
        agents = await self._agents_for(link)
        if not agents:
            await self.client.send_message(chat_id, "You have no agents yet. Create one in the web console.")
            return
        rows = [[Button(f"{a.name} · {a.status.replace('_', ' ')}", f"sel:{a.id}")] for a in agents[:20]]
        await self.client.send_message(chat_id, "Which agent should this chat control?", buttons=rows)

    async def _set_active(self, chat_id: int, agent_id: uuid.UUID) -> str:
        async with transaction(self._sessions) as session:
            link = await session.scalar(select(TelegramLink).where(TelegramLink.chat_id == chat_id))
            agent = await session.get(Agent, agent_id)
            if link is None or agent is None or agent.owner_id != link.user_id:
                raise NotFoundError("agent", agent_id)
            link.active_agent_id = agent_id
            return agent.name

    async def _send_menu(self, chat_id: int, link: TelegramLink | None) -> None:
        if link is None:
            return
        name = "no agent selected"
        if link.active_agent_id:
            async with self._sessions() as session:
                agent = await session.get(Agent, link.active_agent_id)
                if agent is not None:
                    name = agent.name
        await self.client.send_message(
            chat_id,
            f"Agent Factory · controlling {name}.\nSend any message to give it a task, or use the buttons.",
            buttons=[*MAIN_KEYBOARD, [Button("🔀 Switch agent", "agents_menu")]],
        )


def _chat_id(update: dict[str, Any]) -> int | None:
    if "message" in update:
        return int(update["message"]["chat"]["id"])
    if "callback_query" in update:
        message = update["callback_query"].get("message") or {}
        chat = message.get("chat") or {}
        return int(chat["id"]) if "id" in chat else None
    return None
