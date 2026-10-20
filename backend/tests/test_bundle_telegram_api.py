"""Export → import round trip, Telegram channel auth and Study flow, and the HTTP API."""

from __future__ import annotations

import csv
import io
import json
import zipfile
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import respx
from asgi_lifespan import LifespanManager
from pydantic import SecretStr
from sqlalchemy import select

from agent_factory.api.app import create_app
from agent_factory.api.deps import CSRF_HEADER
from agent_factory.db.models import Chunk, ResearchRun, TelegramLink, TelegramLinkCode
from agent_factory.db.session import transaction
from agent_factory.personas.bundle import export_bundle, import_bundle, parse_bundle
from agent_factory.personas.service import compose_persona, load_agent
from agent_factory.providers.registry import breaker_for
from agent_factory.resilience import ResilientCaller
from agent_factory.security import token_digest
from agent_factory.telegram.bot import TelegramBot
from agent_factory.telegram.client import TelegramClient
from tests.conftest import Harness, educated_agent

# ── Export / import ──────────────────────────────────────────────────────────


async def test_export_import_round_trip(harness: Harness) -> None:
    agent_id = await educated_agent(harness)
    filename, payload = await export_bundle(harness.infra.sessions, agent_id)
    assert filename == "agent-a-v1.zip"
    with zipfile.ZipFile(io.BytesIO(payload)) as bundle:
        assert {"persona.md", "persona.json", "knowledge_digest.md", "sources.csv", "chunks.jsonl"} <= set(
            bundle.namelist()
        )
        persona_md = bundle.read("persona.md").decode()
        digest_md = bundle.read("knowledge_digest.md").decode()
        rows = list(csv.DictReader(io.StringIO(bundle.read("sources.csv").decode())))
        chunk_lines = bundle.read("chunks.jsonl").decode().splitlines()
    assert persona_md.startswith("# Agent A — Bookkeeper")
    assert "## Knowledge digest" in persona_md
    assert "[S1]" in persona_md
    assert "Sources:" in digest_md
    assert rows[0]["citation_id"].startswith("S")
    assert {"url", "source_type", "retrieved_at"} <= set(rows[0])
    assert json.loads(chunk_lines[0])["citation_id"]

    persona, chunks = parse_bundle(zip_bytes=payload, persona_json=None, chunks_jsonl=None)
    new_id = await import_bundle(
        harness.infra.sessions,
        harness.providers.embeddings,
        owner_id=harness.owner.id,
        actor="test",
        persona=persona,
        chunks=chunks,
    )
    async with harness.infra.sessions() as session:
        original = await compose_persona(session, await load_agent(session, agent_id))
        imported = await compose_persona(session, await load_agent(session, new_id))
        imported_chunks = list(await session.scalars(select(Chunk.text).where(Chunk.agent_id == new_id)))
        original_chunks = list(await session.scalars(select(Chunk.text).where(Chunk.agent_id == agent_id)))
    assert imported.agent_id != original.agent_id
    assert imported.system_prompt == original.system_prompt
    assert [c.statement for c in imported.knowledge_summary] == [
        c.statement for c in original.knowledge_summary
    ]
    assert [c.id for c in imported.citations] == [c.id for c in original.citations]
    assert {c.url for c in imported.citations} == {c.url for c in original.citations}
    assert sorted(imported_chunks) == sorted(original_chunks)
    assert imported.guardrails == original.guardrails
    # The imported agent can study: a research plan was derived for it.
    run = await harness.ops.request_study(new_id, topic=None, actor="test")
    assert run.kind == "refresh"


def test_import_rejects_invalid_bundles() -> None:
    from agent_factory.errors import InvalidInputError

    with pytest.raises(InvalidInputError, match="not a valid zip"):
        parse_bundle(zip_bytes=b"nope", persona_json=None, chunks_jsonl=None)
    with pytest.raises(InvalidInputError, match=r"persona\.json failed validation"):
        parse_bundle(zip_bytes=None, persona_json=b'{"name": "x"}', chunks_jsonl=None)


# ── Telegram ─────────────────────────────────────────────────────────────────

TG = "https://tg.test"


def _bot(harness: Harness, http: httpx.AsyncClient) -> TelegramBot:
    client = TelegramClient(
        http,
        token="123:abc",
        base_url=TG,
        caller=ResilientCaller(
            name="telegram-test",
            breaker=breaker_for(harness.infra.settings, "telegram-test"),
            limiter=None,
            per_minute=0,
            attempts=1,
        ),
    )
    return TelegramBot(client=client, ops=harness.ops, settings=harness.infra.settings)


def _sent(mock: respx.MockRouter) -> list[dict[str, Any]]:
    return [
        json.loads(call.request.content)
        for call in mock.calls
        if call.request.url.path.endswith("/sendMessage")
    ]


def _message(chat_id: int, text: str) -> dict[str, Any]:
    return {"update_id": 1, "message": {"chat": {"id": chat_id, "type": "private"}, "text": text}}


async def _link_code(harness: Harness, code: str) -> None:
    async with transaction(harness.infra.sessions) as session:
        session.add(
            TelegramLinkCode(
                code_digest=token_digest(harness.infra.settings.session_secret.get_secret_value(), code),
                user_id=harness.owner.id,
                expires_at=datetime.now(UTC) + timedelta(minutes=5),
            )
        )


@respx.mock(assert_all_called=False)
async def test_unlinked_chat_is_rejected_and_link_codes_are_single_use(
    harness: Harness, respx_mock: respx.MockRouter
) -> None:
    respx_mock.post(f"{TG}/bot123:abc/sendMessage").respond(
        200, json={"ok": True, "result": {"message_id": 7}}
    )
    async with httpx.AsyncClient() as http:
        bot = _bot(harness, http)
        await bot.handle_update(_message(555, "/study accruals"))
        assert "isn't linked" in _sent(respx_mock)[-1]["text"]
        async with harness.infra.sessions() as session:
            assert await session.scalar(select(ResearchRun)) is None

        await _link_code(harness, "ABCD2345")
        await bot.handle_update(_message(555, "/link WRONG123"))
        assert "invalid or expired" in _sent(respx_mock)[-1]["text"]
        await bot.handle_update(_message(555, "/link abcd2345"))
        assert any("Linked" in m["text"] for m in _sent(respx_mock))
        await bot.handle_update(_message(777, "/link ABCD2345"))
        assert "invalid or expired" in _sent(respx_mock)[-1]["text"]
    async with harness.infra.sessions() as session:
        chats = list(await session.scalars(select(TelegramLink.chat_id)))
    assert chats == [555]


@respx.mock(assert_all_called=False)
async def test_study_button_flow_and_approval_buttons(harness: Harness, respx_mock: respx.MockRouter) -> None:
    for method in ("sendMessage", "answerCallbackQuery", "editMessageText"):
        respx_mock.post(f"{TG}/bot123:abc/{method}").respond(
            200, json={"ok": True, "result": {"message_id": 9}}
        )
    agent_id = await educated_agent(harness)
    async with transaction(harness.infra.sessions) as session:
        session.add(TelegramLink(user_id=harness.owner.id, chat_id=42, chat_title="me"))
    async with httpx.AsyncClient() as http:
        bot = _bot(harness, http)
        await bot.handle_update(
            {
                "update_id": 2,
                "callback_query": {
                    "id": "cb1",
                    "data": "study",
                    "message": {"chat": {"id": 42}, "message_id": 3},
                },
            }
        )
        prompt = _sent(respx_mock)[-1]
        assert prompt["reply_markup"] == {"force_reply": True, "input_field_placeholder": "Topic to study"}
        await bot.handle_update(_message(42, "Accrual accounting"))
        assert "Studying “Accrual accounting”" in _sent(respx_mock)[-1]["text"]
        async with harness.infra.sessions() as session:
            run = await session.scalar(select(ResearchRun).where(ResearchRun.kind == "study"))
        assert run is not None
        assert run.topic == "Accrual accounting"
        assert ("run_research", (str(run.id),)) in harness.queue.jobs

        await bot.handle_update(_message(42, "/pause"))
        assert "paused" in _sent(respx_mock)[-1]["text"]
        async with harness.infra.sessions() as session:
            assert (await load_agent(session, agent_id)).paused is True


async def test_webhook_requires_secret_token(harness: Harness) -> None:
    settings = harness.infra.settings.model_copy(
        update={"telegram_bot_token": SecretStr("123:abc"), "telegram_api_base_url": TG}
    )
    app = create_app(settings, infra=harness.infra, queue=harness.queue, start_telegram=False)
    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            update = _message(1, "/start")
            denied = await client.post("/telegram/webhook", json=update)
            assert denied.status_code == 403
            wrong = await client.post(
                "/telegram/webhook", json=update, headers={"X-Telegram-Bot-Api-Secret-Token": "nope"}
            )
            assert wrong.status_code == 403
            with respx.mock(assert_all_called=False) as mock:
                mock.post(f"{TG}/bot123:abc/sendMessage").respond(
                    200, json={"ok": True, "result": {"message_id": 1}}
                )
                ok = await client.post(
                    "/telegram/webhook",
                    json=update,
                    headers={"X-Telegram-Bot-Api-Secret-Token": "hook-secret_123"},
                )
            assert ok.status_code == 200


# ── HTTP API ─────────────────────────────────────────────────────────────────


async def _login(api: httpx.AsyncClient) -> None:
    response = await api.post(
        "/api/auth/login", json={"email": "owner@example.com", "password": "correct horse battery staple"}
    )
    assert response.status_code == 200, response.text


async def test_auth_and_csrf(api: httpx.AsyncClient) -> None:
    assert (await api.get("/healthz")).json() == {"status": "ok"}
    ready = await api.get("/readyz")
    assert ready.status_code == 200
    assert (await api.get("/api/agents")).status_code == 401
    state = (await api.get("/api/auth/state")).json()
    assert state == {"needs_setup": False, "user": None}
    bad = await api.post("/api/auth/login", json={"email": "owner@example.com", "password": "wrong"})
    assert bad.status_code == 401
    no_csrf = await api.post(
        "/api/auth/login",
        json={"email": "owner@example.com", "password": "x"},
        headers={CSRF_HEADER: "nope"},
    )
    assert no_csrf.status_code == 403
    await _login(api)
    assert (await api.get("/api/auth/me")).json()["email"] == "owner@example.com"
    setup_again = await api.post(
        "/api/auth/setup",
        json={"email": "x@example.com", "display_name": "X", "password": "another long password"},
    )
    assert setup_again.status_code == 409


async def test_agent_lifecycle_over_http(api: httpx.AsyncClient, harness: Harness) -> None:
    await _login(api)
    created = await api.post(
        "/api/agents",
        json={
            "job_description": "Customer support specialist for a SaaS product: answer billing questions, "
            "triage bugs, and write help-center articles.",
            "autonomy_level": "advisor",
            "source_types": ["web", "docs"],
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    agent_id = body["agent"]["id"]
    assert body["agent"]["name"] == "Agent A"
    assert body["agent"]["status"] == "studying"
    assert body["agent"]["autonomy_level"] == "advisor"
    assert ("run_research", (body["research_run_id"],)) in harness.queue.jobs

    early = await api.post(f"/api/agents/{agent_id}/messages", json={"content": "hello"})
    assert early.status_code == 409

    await harness.engine.run_research(body["research_run_id"])
    detail = (await api.get(f"/api/agents/{agent_id}")).json()
    assert detail["status"] == "ready"
    assert detail["research_plan"]["role_title"] == "Bookkeeper"
    assert detail["latest_research"]["status"] == "completed"

    persona = (await api.get(f"/api/agents/{agent_id}/persona")).json()
    edit = await api.put(
        f"/api/agents/{agent_id}/persona",
        json={
            "name": "Agent Ada",
            "avatar": {"kind": "emoji", "value": "🧾", "hue": 200},
            "role_summary": persona["content"]["role_summary"],
            "system_prompt": persona["content"]["system_prompt"] + " Always show your working.",
            "tone": "Warm and exact.",
            "capabilities": persona["content"]["capabilities"],
            "out_of_scope": persona["content"]["out_of_scope"],
            "quality_standards": persona["content"]["quality_standards"],
            "remove_claim_ids": [persona["content"]["knowledge_summary"][0]["id"]],
            "change_note": "Tone and name",
        },
    )
    assert edit.status_code == 200, edit.text
    assert edit.json()["version"] == 2
    diff = (await api.get(f"/api/agents/{agent_id}/persona/diff", params={"from": 1, "to": 2})).json()
    assert {"name", "tone", "system_prompt", "knowledge_summary", "avatar"} <= {
        c["field"] for c in diff["changes"]
    }
    rollback = await api.post(f"/api/agents/{agent_id}/persona/rollback", json={"version": 1})
    assert rollback.json()["version"] == 3
    assert (await api.get(f"/api/agents/{agent_id}")).json()["name"] == "Agent A"

    guardrails = (await api.get(f"/api/agents/{agent_id}/guardrails")).json()["content"]
    guardrails["autonomy_level"] = "full"
    guardrails["tool_allowlist"] = ["knowledge_search", "not_a_tool"]
    bad = await api.put(
        f"/api/agents/{agent_id}/guardrails", json={"guardrails": guardrails, "change_note": "x"}
    )
    assert bad.status_code == 422
    guardrails["tool_allowlist"] = ["knowledge_search", "web_search"]
    good = await api.put(
        f"/api/agents/{agent_id}/guardrails", json={"guardrails": guardrails, "change_note": "x"}
    )
    assert good.json()["version"] == 2
    versions = (await api.get(f"/api/agents/{agent_id}/guardrails/versions")).json()
    assert [v["version"] for v in versions] == [2, 1]

    sources = (await api.get(f"/api/agents/{agent_id}/knowledge/sources")).json()
    assert sources["total"] > 0
    assert sources["items"][0]["citation_id"]
    hits = (
        await api.get(f"/api/agents/{agent_id}/knowledge/search", params={"q": "reconcile bank statement"})
    ).json()
    assert hits
    assert hits[0]["score"] > 0
    stats = (await api.get(f"/api/agents/{agent_id}/knowledge/stats")).json()
    assert stats["total_sources"] == sources["total"]
    deleted = await api.delete(f"/api/agents/{agent_id}/knowledge/sources/{sources['items'][0]['id']}")
    assert deleted.status_code == 204

    sent = await api.post(f"/api/agents/{agent_id}/messages", json={"content": "How often to reconcile?"})
    assert sent.status_code == 202
    task_run_id = sent.json()["task_run_id"]
    await harness.engine.run_task(task_run_id)
    messages = (await api.get(f"/api/conversations/{sent.json()['conversation_id']}/messages")).json()
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert messages[1]["verification"]["status"] == "verified"
    run = (await api.get(f"/api/task-runs/{task_run_id}")).json()
    assert run["status"] == "completed"

    exported = await api.get(f"/api/agents/{agent_id}/export")
    assert exported.status_code == 200
    assert exported.headers["content-type"] == "application/zip"
    imported = await api.post(
        "/api/agents/import", files={"bundle": ("bundle.zip", exported.content, "application/zip")}
    )
    assert imported.status_code == 201, imported.text
    assert len((await api.get("/api/agents")).json()) == 2

    study = await api.post(f"/api/agents/{agent_id}/study", json={"topic": "payroll"})
    assert study.status_code == 202
    assert study.json()["kind"] == "study"
    again = await api.post(f"/api/agents/{agent_id}/study", json={"topic": None})
    assert again.status_code == 409

    paused = await api.post(f"/api/agents/{agent_id}/pause")
    assert paused.json()["status"] == "paused"
    resumed = await api.post(f"/api/agents/{agent_id}/resume")
    assert resumed.json()["paused"] is False

    audit = (await api.get("/api/audit", params={"agent_id": agent_id})).json()
    actions = {a["action"] for a in audit}
    assert {
        "agent.created",
        "persona.version_created",
        "guardrails.version_created",
        "agent.exported",
    } <= actions

    history = (await api.get(f"/api/agents/{agent_id}/events/history")).json()
    assert any(e["type"] == "agent.ready" for e in history)
    ready = next(e for e in history if e["type"] == "agent.ready")
    one_run = (
        await api.get(f"/api/agents/{agent_id}/events/history", params={"run_id": ready["run_id"]})
    ).json()
    assert one_run
    assert {e["run_id"] for e in one_run} == {ready["run_id"]}


async def test_settings_credentials_are_write_only(api: httpx.AsyncClient) -> None:
    await _login(api)
    stored = await api.put("/api/settings/credentials/tavily_api_key", json={"value": "tvly-1234567890abcd"})
    assert stored.status_code == 200
    assert stored.json() == {
        "name": "tavily_api_key",
        "configured": True,
        "source": "database",
        "last4": "abcd",
        "updated_at": stored.json()["updated_at"],
    }
    listing = (await api.get("/api/settings/credentials")).json()
    assert "tvly-1234567890abcd" not in json.dumps(listing)
    unknown = await api.put("/api/settings/credentials/aws_secret", json={"value": "12345678"})
    assert unknown.status_code == 404
    link = await api.post("/api/settings/telegram/link-code")
    assert link.status_code == 409  # no bot token in tests
    view = (await api.get("/api/settings")).json()
    assert view["app_env"] == "local"
    assert {s["name"] for s in view["services"]} >= {"postgres", "redis", "telegram"}


async def test_approvals_inbox_over_http(api: httpx.AsyncClient, harness: Harness) -> None:
    await _login(api)
    agent_id = await educated_agent(harness)
    harness.llm.handlers["Draft"] = lambda _: {
        "answer": "Sending [E1].",
        "proposed_actions": [{"tool": "send_telegram_message", "args": {"text": "Report"}}],
    }
    sent = await api.post(f"/api/agents/{agent_id}/messages", json={"content": "Send me the report"})
    await harness.engine.run_task(sent.json()["task_run_id"])
    pending = (await api.get("/api/approvals")).json()
    assert len(pending) == 1
    assert pending[0]["agent_name"] == "Agent A"
    decided = await api.post(f"/api/approvals/{pending[0]['id']}/decision", json={"approve": True})
    assert decided.json()["status"] == "approved"
    assert decided.json()["decision_channel"] == "web"
    twice = await api.post(f"/api/approvals/{pending[0]['id']}/decision", json={"approve": False})
    assert twice.status_code == 409
    assert (await api.get("/api/approvals")).json() == []
