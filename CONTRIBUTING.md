# Contributing

## Workflow

1. Branch from `main`: `feat/<area>-<short-name>` or `fix/<short-name>`.
2. Commit with [Conventional Commits](https://www.conventionalcommits.org/): `feat(factory): add coverage evaluator`.
3. Open a PR using the template. CI must be green, including the Playwright E2E job (the walking
   skeleton: create agent → ready for duty → verified chat → export).

## Standards

Everything in the **Code quality — acceptance criteria** section of [`CLAUDE.md`](CLAUDE.md) applies to
every PR, whether written by a person or by Claude. UI work follows
[`docs/DESIGN_SYSTEM.md`](docs/DESIGN_SYSTEM.md); assumptions go in [`docs/DECISIONS.md`](docs/DECISIONS.md).

## Local checks (the same gates CI runs)

```bash
pre-commit run --all-files

# Backend (needs postgres + redis: docker compose up -d postgres redis)
cd backend
uv run ruff check . && uv run ruff format --check .
uv run mypy src tests evals
uv run pytest -q
uv run python -m evals.run --ci

# API contract: regenerate after changing request/response models
uv run agent-factory openapi -o ../frontend/openapi.json && (cd ../frontend && npm run gen:api)

# Frontend
cd ../frontend
npm run format:check && npm run lint && npm run typecheck && npm test && npm run build

# End to end (whole stack, deterministic providers)
cd ..
docker compose -f docker-compose.yml -f docker-compose.e2e.yml --profile app up -d --build --wait
(cd frontend && npm run test:e2e)

# Infrastructure
(cd infra/terraform && terraform fmt -check -recursive && terraform init -backend=false && terraform validate && terraform test)
```

## Secrets

Never commit `.env`, keys, or tokens. `gitleaks` runs in pre-commit; enable GitHub secret scanning and
push protection on the repository.
