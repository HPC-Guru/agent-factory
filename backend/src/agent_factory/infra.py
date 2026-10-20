"""Process-wide infrastructure shared by the API and the worker."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from cryptography.exceptions import InvalidTag
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from agent_factory.config import Settings
from agent_factory.db.models import ProviderCredential
from agent_factory.db.session import SessionFactory, create_engine, create_session_factory
from agent_factory.errors import ConfigError
from agent_factory.events import EventBus
from agent_factory.logs import get_logger
from agent_factory.security import CredentialCipher, cipher_from_settings

log = get_logger(__name__)


@dataclass
class Infrastructure:
    settings: Settings
    engine: AsyncEngine
    sessions: SessionFactory
    redis: Redis
    events: EventBus
    cipher: CredentialCipher
    checkpoint_pool: AsyncConnectionPool[Any] | None = None

    async def open_checkpoint_pool(self) -> AsyncConnectionPool[Any]:
        if self.checkpoint_pool is None:
            pool: AsyncConnectionPool[Any] = AsyncConnectionPool(
                conninfo=self.settings.libpq_url,
                max_size=self.settings.db_pool_size,
                kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
                # Verify on checkout (like SQLAlchemy's pool_pre_ping) so a Postgres restart
                # doesn't hand dead connections to the next jobs.
                check=AsyncConnectionPool.check_connection,
                open=False,
            )
            await pool.open()
            self.checkpoint_pool = pool
        return self.checkpoint_pool

    async def credentials(self) -> dict[str, str]:
        """Decrypted provider credentials saved from the Settings screen."""
        async with self.sessions() as session:
            rows = (await session.scalars(select(ProviderCredential))).all()
        result: dict[str, str] = {}
        for row in rows:
            try:
                result[row.name] = self.cipher.decrypt(row.ciphertext)
            except (InvalidTag, ValueError, ConfigError) as exc:
                # One undecryptable row (e.g. after a key rotation) must not block the others.
                log.error("credential_decrypt_failed", name=row.name, error=type(exc).__name__)
        return result

    async def aclose(self) -> None:
        if self.checkpoint_pool is not None:
            await self.checkpoint_pool.close()
        await self.redis.aclose()
        await self.engine.dispose()


def create_infrastructure(settings: Settings) -> Infrastructure:
    engine = create_engine(settings)
    sessions = create_session_factory(engine)
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    return Infrastructure(
        settings=settings,
        engine=engine,
        sessions=sessions,
        redis=redis,
        events=EventBus(sessions, redis),
        cipher=cipher_from_settings(settings),
    )
