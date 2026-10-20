"""Test infrastructure: a dedicated Postgres database, Redis db 15, and fake providers.

Requires Postgres (pgvector) and Redis — `docker compose up -d postgres redis` locally; CI
provides them as service containers. DATABASE_URL points at the main database; tests use
`<name>_test` alongside it, recreated once per session.
"""

from __future__ import annotations

import asyncio
import os
import sys
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import psycopg
import pytest
from alembic import command
from alembic.config import Config
from asgi_lifespan import LifespanManager
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from sqlalchemy import text

if sys.platform == "win32":
    # psycopg's async mode needs a selector loop on Windows hosts (containers/CI are Linux).
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from agent_factory.api.app import create_app
from agent_factory.api.deps import CSRF_HEADER, CSRF_VALUE
from agent_factory.config import Settings, get_settings
from agent_factory.db.models import User
from agent_factory.db.session import transaction
from agent_factory.engine import Engine
from agent_factory.infra import Infrastructure, create_infrastructure
from agent_factory.providers.registry import Providers
from agent_factory.research.tools import build_research_tools
from agent_factory.schemas.persona import AutonomyLevel, SourceType
from agent_factory.security import hash_password
from agent_factory.services import AgentOps
from tests.fakes import FakeLLM, RecordingNotifier, RecordingQueue, make_providers

BACKEND = Path(__file__).resolve().parents[1]


def _base_url() -> str:
    url = os.environ.get("DATABASE_URL") or get_settings().libpq_url
    return url.replace("postgresql+psycopg://", "postgresql://")


def _test_url() -> str:
    base, _, name = _base_url().rpartition("/")
    return f"{base}/{name.split('?')[0]}_test"


@pytest.fixture(scope="session", autouse=True)
def database() -> str:
    base, _, name = _base_url().rpartition("/")
    test_name = f"{name.split('?')[0]}_test"
    with psycopg.connect(_base_url(), autocommit=True) as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{test_name}" WITH (FORCE)')
        conn.execute(f'CREATE DATABASE "{test_name}"')
    url = f"{base}/{test_name}"
    os.environ["DATABASE_URL"] = url
    os.environ["REDIS_URL"] = os.environ.get("TEST_REDIS_URL", "redis://127.0.0.1:6379/15")
    os.environ.setdefault("APP_ENV", "local")
    get_settings.cache_clear()
    command.upgrade(Config(str(BACKEND / "alembic.ini")), "head")

    async def setup_checkpointer() -> None:
        async with AsyncPostgresSaver.from_conn_string(url) as saver:
            await saver.setup()

    asyncio.run(setup_checkpointer())
    return url


@pytest.fixture
def settings(database: str) -> Settings:
    return Settings(
        database_url=database,
        redis_url=os.environ["REDIS_URL"],
        app_env_override="local",
        research_max_domains=3,
        research_queries_per_domain=2,
        research_results_per_query=2,
        research_max_coverage_loops=2,
        research_concurrency=2,
        verify_max_revise_loops=2,
        runtime_max_act_steps=2,
        session_secret="test-session-secret-value",
        data_encryption_key="a" * 64,
        telegram_webhook_secret="hook-secret_123",
    )


_TABLES = (
    "audit_log, provider_credentials, telegram_link_codes, telegram_links, events, approvals, "
    "messages, task_runs, conversations, chunks, sources, research_runs, guardrails_versions, "
    "skill_versions, persona_versions, agents, user_sessions, users, checkpoints, checkpoint_blobs, checkpoint_writes"
)


@pytest.fixture
async def infra(settings: Settings) -> AsyncIterator[Infrastructure]:
    instance = create_infrastructure(settings)
    async with instance.engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {_TABLES} RESTART IDENTITY CASCADE"))
    await instance.redis.flushdb()
    yield instance
    await instance.aclose()


@pytest.fixture
def llm() -> FakeLLM:
    return FakeLLM()


@pytest.fixture
def providers(llm: FakeLLM) -> Providers:
    return make_providers(llm)


@pytest.fixture
def queue() -> RecordingQueue:
    return RecordingQueue()


@pytest.fixture
def notifier() -> RecordingNotifier:
    return RecordingNotifier()


@pytest.fixture
async def checkpointer(infra: Infrastructure) -> AsyncPostgresSaver:
    pool = await infra.open_checkpoint_pool()
    return AsyncPostgresSaver(conn=pool)


@dataclass
class Harness:
    infra: Infrastructure
    engine: Engine
    ops: AgentOps
    queue: RecordingQueue
    notifier: RecordingNotifier
    llm: FakeLLM
    providers: Providers
    owner: User


async def make_owner(infra: Infrastructure) -> User:
    async with transaction(infra.sessions) as session:
        user = User(
            id=uuid.uuid4(),
            email="owner@example.com",
            display_name="Owner",
            password_hash=hash_password("correct horse battery staple"),
            is_owner=True,
        )
        session.add(user)
    return user


def build_engine(
    infra: Infrastructure,
    checkpointer: AsyncPostgresSaver,
    queue: RecordingQueue,
    notifier: RecordingNotifier,
    providers: Providers,
) -> Engine:
    async def providers_factory() -> Providers:
        return providers

    return Engine(
        infra=infra,
        checkpointer=checkpointer,
        queue=queue,
        notifier=notifier,
        providers_factory=providers_factory,
        tools_factory=lambda p: build_research_tools(
            p.search, p.extractor, p.transcripts, concurrency=2, enable_youtube=True
        ),
    )


@pytest.fixture
async def harness(
    infra: Infrastructure,
    checkpointer: AsyncPostgresSaver,
    queue: RecordingQueue,
    notifier: RecordingNotifier,
    llm: FakeLLM,
    providers: Providers,
) -> AsyncIterator[Harness]:
    owner = await make_owner(infra)
    engine = build_engine(infra, checkpointer, queue, notifier, providers)

    async def keep_open() -> None:
        return None

    # Engine closes providers after each job; tests reuse one set, so make aclose a no-op.
    providers.aclose = keep_open  # type: ignore[method-assign]
    yield Harness(
        infra=infra,
        engine=engine,
        ops=AgentOps(infra, queue),
        queue=queue,
        notifier=notifier,
        llm=llm,
        providers=providers,
        owner=owner,
    )
    await providers.http.aclose()


JOB_DESCRIPTION = (
    "Bookkeeper for a small retail business: record daily transactions, reconcile bank and card "
    "accounts monthly, prepare month-end reports, and keep records audit-ready."
)


async def educated_agent(h: Harness, **kwargs: object) -> uuid.UUID:
    """Create an agent and run its initial education through the real Factory graph."""
    agent, run = await h.ops.create_agent(
        owner_id=h.owner.id,
        actor="test",
        job_description=JOB_DESCRIPTION,
        name=str(kwargs.get("name", "Agent A")),
        autonomy=AutonomyLevel(str(kwargs.get("autonomy", "supervised"))),
        source_types=[SourceType.WEB, SourceType.DOCS],
    )
    await h.engine.run_research(str(run.id))
    return agent.id


@pytest.fixture
async def api(harness: Harness) -> AsyncIterator[httpx.AsyncClient]:
    async def providers_factory() -> Any:
        return harness.providers

    app = create_app(
        harness.infra.settings,
        infra=harness.infra,
        queue=harness.queue,
        providers_factory=providers_factory,
        start_telegram=False,
    )
    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test", headers={CSRF_HEADER: CSRF_VALUE}
        ) as client:
            yield client
