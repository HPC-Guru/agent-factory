"""Liveness, readiness, and the Telegram webhook endpoint."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Header, HTTPException, Request, Response, status
from sqlalchemy import text

from agent_factory.api.deps import ContainerDep
from agent_factory.logs import get_logger
from agent_factory.security import constant_time_equals

router = APIRouter(tags=["health"])
log = get_logger(__name__)


@router.get("/healthz", operation_id="healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/readyz", operation_id="readyz")
async def readyz(container: ContainerDep, response: Response) -> dict[str, Any]:
    checks: dict[str, str] = {}
    try:
        async with container.infra.sessions() as session:
            await session.execute(text("SELECT 1"))
        checks["postgres"] = "ok"
    except OSError as exc:
        checks["postgres"] = f"down: {type(exc).__name__}"
    try:
        await container.infra.redis.ping()
        checks["redis"] = "ok"
    except OSError as exc:
        checks["redis"] = f"down: {type(exc).__name__}"
    ready = all(v == "ok" for v in checks.values())
    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {"status": "ready" if ready else "not_ready", "checks": checks}


@router.post("/telegram/webhook", status_code=200, include_in_schema=False)
async def telegram_webhook(
    request: Request,
    container: ContainerDep,
    secret: Annotated[str | None, Header(alias="X-Telegram-Bot-Api-Secret-Token")] = None,
) -> dict[str, bool]:
    settings = container.infra.settings
    expected = settings.telegram_webhook_secret.get_secret_value() if settings.telegram_webhook_secret else ""
    if container.bot is None or not expected:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    if not secret or not constant_time_equals(secret, expected):
        log.warning("telegram_webhook_rejected", reason="bad secret token")
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Forbidden")
    update = await request.json()
    if not isinstance(update, dict):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid update")
    await container.bot.handle_update(update)
    return {"ok": True}
