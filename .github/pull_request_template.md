## What this changes

<!-- One or two sentences. Link the milestone (M0–M7) this belongs to. -->

## How it was verified

- [ ] `docker compose --profile local up -d` starts cleanly
- [ ] Backend: `ruff`, `mypy --strict`, `pytest` pass
- [ ] Frontend: `lint`, `typecheck`, `build` pass
- [ ] Walking-skeleton E2E test still passes (from M2.5 on)
- [ ] `.env.example` updated for any new config key
- [ ] `docs/MILESTONE_LOG.md` updated

## Acceptance criteria check (CLAUDE.md)

- [ ] No `pass` / `TODO` / `...` / `NotImplementedError` outside abstract interfaces
- [ ] No hardcoded secrets, model names, or URLs
- [ ] No blocking I/O in async paths
- [ ] Errors raised as typed exceptions, never returned as data
