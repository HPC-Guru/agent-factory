# Agent Factory backend

FastAPI API, Telegram bot, and the arq worker that runs the two LangGraph graphs (Factory and
Runtime). One image, two roles: `agent-factory api` (applies migrations, then serves) and
`agent-factory worker`. Architecture: [`../docs/ARCHITECTURE.md`](../docs/ARCHITECTURE.md).

```bash
uv sync                                   # Python 3.12 + locked dependencies
uv run agent-factory migrate              # Alembic + LangGraph checkpointer tables
uv run agent-factory api                  # http://127.0.0.1:8000 (OpenAPI at /docs)
uv run agent-factory worker               # research and task jobs
uv run agent-factory openapi -o ../frontend/openapi.json
```

Configuration is read only in `src/agent_factory/config.py` (mirrored in `../.env.example`).

Tests use a dedicated `<db>_test` database next to `DATABASE_URL` and Redis db 15:

```bash
uv run pytest -q
uv run python -m evals.run                # verifier accuracy against the configured model
```

`tests/e2e_providers.py` is a deterministic stand-in for Ollama, SearXNG and the public web,
used by `../docker-compose.e2e.yml` for end-to-end tests. It is never part of the runtime image.
