"""arq worker: research (Factory) and task (Runtime) jobs."""

from __future__ import annotations

from typing import Any, ClassVar

import httpx
from arq.connections import ArqRedis, RedisSettings
from arq.worker import Function, func
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from agent_factory.config import get_settings
from agent_factory.engine import Engine
from agent_factory.infra import create_infrastructure
from agent_factory.logs import configure_logging, get_logger
from agent_factory.notify import NullNotifier
from agent_factory.services import ArqJobQueue
from agent_factory.telegram.factory import build_telegram_client
from agent_factory.telegram.notifier import TelegramNotifier
from agent_factory.telemetry import configure_tracing

log = get_logger(__name__)

_settings = get_settings()


async def startup(ctx: dict[str, Any]) -> None:
    configure_logging(_settings.log_level)
    configure_tracing(_settings, service_suffix="worker")
    infra = create_infrastructure(_settings)
    pool = await infra.open_checkpoint_pool()
    checkpointer = AsyncPostgresSaver(conn=pool)
    redis: ArqRedis = ctx["redis"]
    notifier: TelegramNotifier | NullNotifier = NullNotifier()
    http = httpx.AsyncClient(timeout=httpx.Timeout(40.0))
    ctx["telegram_http"] = http
    client = build_telegram_client(_settings, http)
    if client is not None:
        notifier = TelegramNotifier(client, infra.sessions)
    ctx["infra"] = infra
    ctx["engine"] = Engine(
        infra=infra, checkpointer=checkpointer, queue=ArqJobQueue(redis), notifier=notifier
    )
    log.info("worker_started", app_env=_settings.app_env.value, telegram=_settings.telegram_enabled)


async def shutdown(ctx: dict[str, Any]) -> None:
    http: httpx.AsyncClient | None = ctx.get("telegram_http")
    if http is not None:
        await http.aclose()
    infra = ctx.get("infra")
    if infra is not None:
        await infra.aclose()


async def run_research(ctx: dict[str, Any], research_run_id: str) -> None:
    engine: Engine = ctx["engine"]
    await engine.run_research(research_run_id)


async def resume_research(ctx: dict[str, Any], research_run_id: str) -> None:
    engine: Engine = ctx["engine"]
    await engine.run_research(research_run_id, resume=True)


async def run_task(ctx: dict[str, Any], task_run_id: str) -> None:
    engine: Engine = ctx["engine"]
    await engine.run_task(task_run_id)


async def resume_task(ctx: dict[str, Any], task_run_id: str) -> None:
    engine: Engine = ctx["engine"]
    await engine.run_task(task_run_id, resume=True)


async def generate_skills(ctx: dict[str, Any], agent_id: str, actor: str) -> None:
    engine: Engine = ctx["engine"]
    await engine.generate_skills(agent_id, actor)


async def resume_agent(ctx: dict[str, Any], agent_id: str) -> None:
    engine: Engine = ctx["engine"]
    await engine.resume_agent(agent_id)


class WorkerSettings:
    functions: ClassVar[list[Function]] = [
        func(run_research, timeout=6 * 3600, max_tries=1),
        func(resume_research, timeout=6 * 3600, max_tries=1),
        func(run_task, timeout=3600, max_tries=1),
        func(resume_task, timeout=3600, max_tries=1),
        func(resume_agent, timeout=120, max_tries=3),
        func(generate_skills, timeout=1800, max_tries=1),
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(_settings.redis_url)
    max_jobs = 8
    keep_result = 3600
    health_check_interval = 30
