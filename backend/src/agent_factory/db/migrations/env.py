"""Alembic environment: async engine, URL from Settings, advisory lock against concurrent runs."""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import text
from sqlalchemy.engine import Connection

from agent_factory.compat import run
from agent_factory.config import get_settings
from agent_factory.db.models import Base
from agent_factory.db.session import create_engine

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

# Arbitrary constant shared by every process that migrates this database.
_MIGRATION_LOCK_ID = 7_310_442_118


# Tables owned by LangGraph's Postgres checkpointer (created by `agent-factory migrate`), not by
# our models. Autogenerate must never propose dropping them.
_EXTERNAL_TABLES = frozenset(
    {"checkpoints", "checkpoint_blobs", "checkpoint_writes", "checkpoint_migrations"}
)


def include_object(obj: object, name: str | None, type_: str, reflected: bool, compare_to: object) -> bool:
    if type_ == "table" and name in _EXTERNAL_TABLES:
        return False
    table = getattr(obj, "table", None)
    return not (type_ == "index" and getattr(table, "name", None) in _EXTERNAL_TABLES)


def _run_sync(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        include_object=include_object,
    )
    with context.begin_transaction():
        context.run_migrations()


async def _run_async() -> None:
    engine = create_engine(get_settings())
    try:
        async with engine.connect() as connection:
            # Several API replicas may start at once (ECS); only one migrates, the rest wait.
            await connection.execute(text("SELECT pg_advisory_lock(:id)"), {"id": _MIGRATION_LOCK_ID})
            await connection.commit()
            try:
                await connection.run_sync(_run_sync)
                await connection.commit()
            finally:
                await connection.execute(text("SELECT pg_advisory_unlock(:id)"), {"id": _MIGRATION_LOCK_ID})
                await connection.commit()
    finally:
        await engine.dispose()


if context.is_offline_mode():
    context.configure(
        url=get_settings().sqlalchemy_url, target_metadata=target_metadata, include_object=include_object
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    run(_run_async())
