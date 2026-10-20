"""Command-line entry point: `agent-factory api|worker|migrate|openapi`."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from agent_factory.compat import run
from agent_factory.config import get_settings


def _migrate() -> None:
    from alembic import command
    from alembic.config import Config
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

    ini = Path(__file__).resolve().parents[2] / "alembic.ini"
    command.upgrade(Config(str(ini)), "head")

    async def setup_checkpointer() -> None:
        async with AsyncPostgresSaver.from_conn_string(get_settings().libpq_url) as saver:
            await saver.setup()

    run(setup_checkpointer())
    print("migrations applied; checkpointer tables ready")


def _api() -> None:
    import uvicorn

    settings = get_settings()
    uvicorn.run(
        "agent_factory.api.main:app",
        host=settings.api_host,
        port=settings.api_port,
        proxy_headers=True,
        forwarded_allow_ips="*",
        log_config=None,
        timeout_graceful_shutdown=10,
    )


def _worker() -> None:
    from arq.worker import run_worker

    from agent_factory.worker import WorkerSettings

    run_worker(WorkerSettings)  # type: ignore[arg-type]


def _openapi(output: str | None) -> None:
    from agent_factory.api.app import create_app

    document = create_app().openapi()
    text = json.dumps(document, indent=2, sort_keys=False) + "\n"
    if output:
        Path(output).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="agent-factory")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("api", help="run the HTTP API (runs migrations first)")
    sub.add_parser("worker", help="run the arq worker")
    sub.add_parser("migrate", help="apply database migrations and checkpointer setup")
    openapi = sub.add_parser("openapi", help="print the OpenAPI document")
    openapi.add_argument("--output", "-o")
    args = parser.parse_args(argv)
    if args.command == "migrate":
        _migrate()
    elif args.command == "api":
        _migrate()
        _api()
    elif args.command == "worker":
        _worker()
    elif args.command == "openapi":
        _openapi(args.output)


if __name__ == "__main__":
    main()
