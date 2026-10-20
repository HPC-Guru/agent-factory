"""Request dependencies: the app container, authentication, and CSRF protection."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select

from agent_factory.db.models import User, UserSession
from agent_factory.engine import ProvidersFactory
from agent_factory.infra import Infrastructure
from agent_factory.providers.registry import Providers, build_providers
from agent_factory.security import token_digest
from agent_factory.services import AgentOps
from agent_factory.telegram.bot import TelegramBot
from agent_factory.telegram.client import TelegramClient

SESSION_COOKIE = "af_session"
CSRF_HEADER = "x-requested-with"
CSRF_VALUE = "agent-factory"
_PROVIDERS_TTL_S = 300.0


@dataclass
class Container:
    infra: Infrastructure
    ops: AgentOps
    telegram: TelegramClient | None = None
    bot: TelegramBot | None = None
    bot_username: str | None = None
    providers_factory: ProvidersFactory | None = None
    _providers: Providers | None = None
    _providers_at: float = 0.0
    _stale: list[Providers] = field(default_factory=list)

    async def providers(self) -> Providers:
        """Providers for request-time work (knowledge search, import). Rebuilt when keys change."""
        fresh = self._providers is not None and time.monotonic() - self._providers_at < _PROVIDERS_TTL_S
        if fresh and self._providers is not None:
            return self._providers
        if self._providers is not None:
            self._stale.append(self._providers)
        if self.providers_factory is not None:
            self._providers = await self.providers_factory()
        else:
            self._providers = build_providers(
                self.infra.settings,
                redis=self.infra.redis,
                credentials=await self.infra.credentials(),
            )
        self._providers_at = time.monotonic()
        return self._providers

    def invalidate_providers(self) -> None:
        self._providers_at = 0.0

    async def aclose(self) -> None:
        for providers in [*self._stale, *([self._providers] if self._providers else [])]:
            await providers.aclose()


def get_container(request: Request) -> Container:
    container: Container = request.app.state.container
    return container


ContainerDep = Annotated[Container, Depends(get_container)]


async def current_user_optional(request: Request, container: ContainerDep) -> User | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    digest = token_digest(container.infra.settings.session_secret.get_secret_value(), token)
    async with container.infra.sessions() as session:
        row = await session.scalar(
            select(UserSession).where(
                UserSession.token_digest == digest,
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > datetime.now(UTC),
            )
        )
        if row is None:
            return None
        return await session.get(User, row.user_id)


async def current_user(
    user: Annotated[User | None, Depends(current_user_optional)],
) -> User:
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in required")
    return user


UserDep = Annotated[User, Depends(current_user)]


def actor_for(user: User) -> str:
    return f"user:{user.email}"


def parse_uuid(value: str, entity: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{entity} not found") from exc
