"""FastAPI application factory."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import httpx
from arq import create_pool
from arq.connections import RedisSettings
from fastapi import FastAPI, Request, Response, status
from fastapi.responses import JSONResponse
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

from agent_factory.api.deps import CSRF_HEADER, CSRF_VALUE, Container
from agent_factory.api.routes import (
    agents,
    approvals,
    auth,
    chat,
    events,
    health,
    knowledge,
    personas,
    skills,
)
from agent_factory.api.routes import (
    settings as settings_routes,
)
from agent_factory.config import Settings, TelegramMode, get_settings
from agent_factory.engine import ProvidersFactory
from agent_factory.errors import (
    AuthError,
    ConfigError,
    ConflictError,
    GuardrailViolationError,
    InvalidInputError,
    NotFoundError,
    ProviderError,
)
from agent_factory.infra import Infrastructure, create_infrastructure
from agent_factory.logs import configure_logging, get_logger
from agent_factory.services import AgentOps, ArqJobQueue, JobQueue
from agent_factory.telegram.bot import COMMANDS, TelegramBot
from agent_factory.telegram.factory import build_telegram_client
from agent_factory.telemetry import configure_tracing

log = get_logger(__name__)

_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_POLL_LOCK_KEY = "telegram:polling-lock"
_POLL_LOCK_TTL_S = 60


async def _poll_telegram(container: Container, stop: asyncio.Event) -> None:
    """Long-poll getUpdates. A Redis lock keeps exactly one poller across API replicas."""
    assert container.telegram is not None
    assert container.bot is not None
    redis = container.infra.redis
    owner = f"poller:{id(container)}"
    offset: int | None = None
    while not stop.is_set():
        holder = await redis.set(_POLL_LOCK_KEY, owner, nx=True, ex=_POLL_LOCK_TTL_S)
        if not holder and await redis.get(_POLL_LOCK_KEY) != owner:
            await asyncio.sleep(10)
            continue
        await redis.expire(_POLL_LOCK_KEY, _POLL_LOCK_TTL_S)
        try:
            updates = await container.telegram.get_updates(offset, timeout_s=25)
        except ProviderError as exc:
            log.warning("telegram_poll_failed", error=str(exc))
            await asyncio.sleep(5)
            continue
        for update in updates:
            offset = int(update["update_id"]) + 1
            await container.bot.handle_update(update)
    if await redis.get(_POLL_LOCK_KEY) == owner:
        await redis.delete(_POLL_LOCK_KEY)


async def _start_telegram(container: Container) -> asyncio.Task[None] | None:
    settings = container.infra.settings
    if container.telegram is None:
        log.info("telegram_disabled", reason="TELEGRAM_BOT_TOKEN not set")
        return None
    try:
        me = await container.telegram.get_me()
        container.bot_username = str(me.get("username") or "") or None
        await container.telegram.set_my_commands(COMMANDS)
        if settings.telegram_mode is TelegramMode.WEBHOOK:
            if not settings.telegram_webhook_url or settings.telegram_webhook_secret is None:
                raise ConfigError("Webhook mode needs TELEGRAM_WEBHOOK_URL and TELEGRAM_WEBHOOK_SECRET")
            await container.telegram.set_webhook(
                settings.telegram_webhook_url, settings.telegram_webhook_secret.get_secret_value()
            )
            log.info("telegram_mode", mode="webhook", url=settings.telegram_webhook_url)
            return None
        # Polling and webhook delivery are mutually exclusive: clear any registered webhook.
        await container.telegram.delete_webhook()
    except ProviderError as exc:
        log.error("telegram_start_failed", error=str(exc))
        return None
    log.info("telegram_mode", mode="polling", bot=container.bot_username)
    stop = asyncio.Event()
    task = asyncio.create_task(_poll_telegram(container, stop), name="telegram-poller")
    task.add_done_callback(lambda _: stop.set())
    return task


def create_app(
    settings: Settings | None = None,
    *,
    infra: Infrastructure | None = None,
    queue: JobQueue | None = None,
    providers_factory: ProvidersFactory | None = None,
    start_telegram: bool = True,
) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging(settings.log_level)
        configure_tracing(settings, service_suffix="api")
        own_infra = infra or create_infrastructure(settings)
        arq_pool = None
        job_queue = queue
        if job_queue is None:
            arq_pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
            job_queue = ArqJobQueue(arq_pool)
        ops = AgentOps(own_infra, job_queue)
        http = httpx.AsyncClient(timeout=httpx.Timeout(40.0))
        client = build_telegram_client(settings, http)
        container = Container(
            infra=own_infra,
            ops=ops,
            telegram=client,
            bot=TelegramBot(client=client, ops=ops, settings=settings) if client else None,
            providers_factory=providers_factory,
        )
        app.state.container = container
        poller = await _start_telegram(container) if start_telegram else None
        log.info("api_started", app_env=settings.app_env.value)
        try:
            yield
        finally:
            if poller is not None:
                poller.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await poller
            await container.aclose()
            await http.aclose()
            if arq_pool is not None:
                await arq_pool.aclose()
            if infra is None:
                await own_infra.aclose()

    app = FastAPI(
        title="Agent Factory API",
        version="1.0.0",
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )

    @app.middleware("http")
    async def csrf_guard(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        """Cookie-authenticated writes must carry a header browsers won't send cross-site."""
        if (
            request.method in _UNSAFE_METHODS
            and request.url.path.startswith("/api/")
            and request.headers.get(CSRF_HEADER) != CSRF_VALUE
        ):
            return JSONResponse({"detail": "Missing CSRF header"}, status_code=status.HTTP_403_FORBIDDEN)
        return await call_next(request)

    def _error(code: int) -> Callable[[Request, Exception], Awaitable[JSONResponse]]:
        async def handler(_: Request, exc: Exception) -> JSONResponse:
            return JSONResponse({"detail": str(exc)}, status_code=code)

        return handler

    app.add_exception_handler(NotFoundError, _error(status.HTTP_404_NOT_FOUND))
    app.add_exception_handler(ConflictError, _error(status.HTTP_409_CONFLICT))
    app.add_exception_handler(InvalidInputError, _error(status.HTTP_422_UNPROCESSABLE_CONTENT))
    app.add_exception_handler(GuardrailViolationError, _error(status.HTTP_422_UNPROCESSABLE_CONTENT))
    app.add_exception_handler(AuthError, _error(status.HTTP_401_UNAUTHORIZED))
    app.add_exception_handler(ConfigError, _error(status.HTTP_503_SERVICE_UNAVAILABLE))
    app.add_exception_handler(ProviderError, _error(status.HTTP_502_BAD_GATEWAY))

    for router in (
        health.router,
        auth.router,
        agents.router,
        personas.router,
        personas.policy_router,
        knowledge.router,
        chat.router,
        approvals.router,
        settings_routes.router,
        skills.router,
        events.router,
    ):
        app.include_router(router)

    if settings.otel_exporter_otlp_endpoint:
        FastAPIInstrumentor.instrument_app(app, excluded_urls="healthz,readyz")
    return app
