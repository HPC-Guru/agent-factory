# Milestone Log

Append a dated entry after each milestone: what was built, commands run, results, known gaps.

---

## 2026-10-19 — Starter repository

**Built:** master spec (`CLAUDE.md`, v1.1), docker-compose (postgres/pgvector, redis, ollama, searxng; app-service slots), SearXNG settings with JSON enabled, devcontainer, bootstrap and dev-up scripts, CI / deploy / CodeQL workflows (self-gating), Dependabot, pre-commit, templates, docs.

**Verified:** YAML/JSON syntax of every config file; `docker compose config` resolves for both `local` and `app` profiles; shell scripts pass shellcheck.

**Not yet verified:** `dev-up.sh` against live containers (image pulls were not possible in the build environment). First run on a real machine is the test — confirm SearXNG answers JSON with HTTP 200.

**Next:** M0 — competitive analysis.

---

## 2026-10-19 — M0: Competitive analysis

**Built:** `docs/COMPETITIVE_ANALYSIS.md` — 10 platforms reviewed, a 17-row feature matrix mapped to spec requirements, 5 differentiators (self-education with cited coverage; per-answer claim verification; portable Persona + Education bundle; Study-on-command; own-the-stack local → AWS), table stakes, non-goals, risks, and 29 cited sources.

**Commands run:** web search and fetch only (no code in this milestone, so there is no stack or test suite to run yet).

**Sourcing:** primary vendor pages where reachable; third-party sources marked "(secondary)"; unverified points marked "(TK)". The OpenAI AgentKit page returned HTTP 403 to direct fetch, so its 2026-11-30 wind-down date is taken from the search index copy.

**Known gaps:** most matrix cells for 2026 features rest on secondary sources; "—" means not found, not proven absent. No hands-on product trials.

**Open for owner:** (1) adopt Agent Skills export? (2) add MCP tool sources and scheduled runs to the spec for M1?

**Next:** M1 — Architecture.

---

## 2026-10-19 — M1–M5: Architecture, foundation, skeleton, Factory, Runtime, API & Telegram

Built continuously at the owner's request ("complete full build"); each milestone was run and tested.

**Built:** backend package (`backend/src/agent_factory`): config + APP_ENV detection; provider protocols with Ollama, Anthropic and **OpenAI-compatible** LLMs (added this session for free hosted tiers), Ollama/Voyage embeddings, SearXNG/Tavily search, builtin/Firecrawl extraction; retries with jitter, circuit breakers, Redis token buckets; SQLAlchemy models + Alembic (advisory lock, pgvector); Factory graph (plan → parallel `Send` research → coverage loop → knowledge base → persona → claim validation → publish); Runtime graph (load → plan → act → verify → revise → approval gate → deliver) with autonomy levels and hard guardrails; export/import bundle; event bus + SSE; Telegram bot (linking, inline buttons, Study flow, polling/webhook); FastAPI app with session auth and CSRF guard; arq worker; multi-stage backend Dockerfile (pinned digests, non-root, healthchecks for both roles). `docs/ARCHITECTURE.md` documents the system as built (M1 had been skipped). Event history gained a `run_id` filter.

**Commands run (final):**
- `uv run ruff check . && uv run ruff format --check .` → `All checks passed!` · `89 files already formatted`
- `uv run mypy src tests evals` → `Success: no issues found in 88 source files`
- `uv run pytest -q` → `68 passed in 91.33s`
- `uv run agent-factory openapi` vs `frontend/openapi.json` → in sync
- `uv run python -m evals.run --ci` → dataset OK (24 cases: 10 supported / 7 contradicted / 7 unverifiable); **skipped** — no model reachable
- `docker compose --profile app up -d api worker` → api, worker healthy; migrations applied; `/readyz` → postgres ok, redis ok

**Known gaps:** the verifier eval has not yet been run against a real model (CI runs it when `EVAL_*` provider variables are set). Telegram is tested with a mocked Bot API, not a live bot.

---

## 2026-10-19 — M6: Web console

**Built:** `frontend/` — Next.js 16 App Router, TypeScript, Tailwind 4, shadcn/ui (Radix), Motion, TanStack Query; typed client generated from the backend OpenAPI (`openapi-typescript` + `openapi-fetch`); same-origin `/api` proxy route handler (streams SSE). "Field Manual" design system (`docs/DESIGN_SYSTEM.md`): OKLCH tokens, Fraunces / Schibsted Grotesk / JetBrains Mono, agent seals, motion language, no-flash light/dark/system theming. Screens: login/setup, Agent Gallery (live statuses, import), Create Agent (live dossier preview), Live Education (phase rail, streaming research feed, coverage meters, the Ready-for-Duty moment), Agent Workspace (chat, verification badges, claims and evidence, task trace, inline approvals), Persona Editor (versioned save bar, word-level side-by-side diff, forward-only restore), Guardrails Editor (autonomy, tool allowlist, budgets, domains, hard guardrails), Knowledge Library (freshness, semantic search, sources), Approvals Inbox, Activity (audit), Settings (services, providers, write-only keys, Telegram linking). ⌘K command palette, skip link, mobile drawer. Frontend Dockerfile (standalone, pinned digest, non-root, healthcheck). E2E provider doubles (`backend/tests/e2e_providers.py`, `docker-compose.e2e.yml`).

**Bugs found and fixed by running it:** shared mutable arrays in the research-event reducer (duplicate feed items); shadcn `CommandDialog` without a `Command` root (palette crash); the Ready moment missed when research finished before the page subscribed; light-theme contrast on ochre chips; an invalid `<dl>` structure; the gap-reason labels didn't match backend values.

**Commands run (final):**
- `npm run format:check` → `All matched files use Prettier code style!`; `npm run lint` → exit 0; `npm run typecheck` → exit 0
- `npm test` → `Test Files 2 passed · Tests 11 passed`
- `npm run build` → all routes built (static, partial-prerender and the dynamic `/api/[...path]` proxy)
- `npx playwright test` against the production containers on a **fresh** stack (first-run setup) → `15 passed (2.4m)`: walking skeleton (create → ready for duty → verified chat → export zip with all five files), education timeline, persona edit → diff → restore, guardrails versioning, budget validation, Study flow, theme persistence without flash, command palette by keyboard, skip link/landmarks, write-only keys, axe WCAG 2.2 AA on all 10 screens in light and dark plus login, phone-width drawer and no horizontal scroll

**Known gaps:** screenshots and E2E use fixture sources; no visual-regression baselines yet.

---

## 2026-10-19 — M7: Ship

**Built:** `infra/terraform/` — VPC (2 AZs, NAT), ECR (immutable, scan on push), ECS Fargate cluster with `api`/`worker`/`web` services (Service Connect, circuit-breaker rollback, CPU + memory autoscaling for workers), RDS Postgres 16 (encrypted, TLS-only, pgvector via migration), ElastiCache Valkey (TLS + auth), ALB (HTTP→HTTPS, TLS 1.3 policy, only `/telegram/webhook` routed to the API), optional Route 53 + ACM, Secrets Manager (infra secret + operator-filled providers secret), CloudWatch logs and alarms → SNS, GitHub OIDC deploy role scoped to the `production` environment. `infra/ecs/*.json` task definitions shared by Terraform (`templatefile`) and the deploy workflow (`envsubst`). CI: hygiene, backend, frontend, infra (`fmt`, `validate`, `test`), E2E on the compose stack. Deploy: approval-gated build → push → api → worker → web → smoke test. Dependabot for uv, npm, docker, terraform; pre-commit updated (ruff, gitleaks, shellcheck, terraform_fmt, Prettier, OpenAPI contract). README with screenshots; runbook, contributing and `.env.example` (every config key) rewritten; devcontainer gets Node 24 + Terraform.

**Commands run:**
- `terraform fmt -check -recursive` → exit 0; `terraform validate` → `Success! The configuration is valid.`
- `terraform test` (mocked providers, full mocked apply) → `2 passed, 0 failed` (13 assertions on rendering, secrets, routing, encryption, autoscaling, outputs; `ollama` rejected on AWS)
- `actionlint` on ci/deploy/codeql workflows → exit 0; deploy render step dry-run with `envsubst` → valid JSON, no unrendered placeholders
- `shellcheck` on scripts → clean; `pre-commit validate-config` → ok; `docker compose … config --quiet` (all profiles and the E2E overlay) → ok

**Known gaps:** no `terraform apply` against a real AWS account has been run (no account in this environment). The repository is not yet a git repo or on GitHub, so CI and Dependabot have not run there. License still to be chosen by the owner.

---

## 2026-10-19 — Brand kit: "The Precision Matrix"

**Built:** installed the owner's brand kit (2D + 3D sheets in `docs/brand/`). Logo artwork is cut from the sheets by `docs/brand/extract_brand_assets.py` (annotation removal, luminance key): 3D main logo with extruded wordmark (sign-in stage), bevelled 3D squircle icon (sidebar mark, favicon, Apple touch icon), 2D logo, horizontal lockup, neural-core micro badge (Ready-for-Duty stamp). New tokens for the kit palette in both themes, Montserrat / Plus Jakarta Sans / Martian Mono, matrix node-grid texture, metallic gradient accents, redrawn agent seals. `docs/DESIGN_SYSTEM.md` rewritten.

**Commands run:** `npx tsc --noEmit` → exit 0; `npm run lint` → exit 0; `npm run format:check` → clean; `npm test` → 11 passed; web image rebuilt; `npx playwright test` → `15 passed (2.7m)` including axe WCAG 2.2 AA on every screen in light and dark (the first rebrand run caught a logo-link name mismatch and light-theme status contrast; both fixed).

**Known gaps:** the logo is raster (cut from the kit sheets), so very large or print uses need vector masters from the designer; a faint guide trace remains on the 3D logo's baseline at high zoom.

## 2026-10-20 — Agent Skills, Skills library, Bring your own

**Built:** every core task of an agent's job becomes an Agent Skill (`SKILL.md` + `references/knowledge.md` + `references/sources.md`), written from the agent's cited knowledge after its initial education (`generate_skills` job) or on demand. Skills are versioned (`skill_versions`), editable in the console (new version per save, diff, forward-only rollback, retire), downloadable one at a time (zip with the folder at the root, as claude.ai expects) or as a set with a README index and install guide. Every export carries license and provenance metadata (`SKILLS_LICENSE`, `SKILLS_PUBLISHER`, source agent, role, persona/skill version, dates, origin). Names are unique across the owner's library. New console screens: agent **Skills** tab, skill detail (files / edit / history), global **Skills library** (`/skills`, search, stats, download all). **Bring your own:** upload a persona file and `SKILL.md` files or zips on the Create screen; the server parses and repairs them (warnings shown before commissioning); the planner must cover each imported skill, persona synthesis keeps the owner's intent, and skill generation refines each import into a cited version 2 (original kept as version 1).

**Fixed along the way:** `unique_name` could loop forever for names near the 64-character limit (the counter was truncated away) — found when an E2E worker sat at 100% CPU; the LangGraph checkpoint pool now verifies connections on checkout (after a Postgres restart, each research job had drawn a dead connection and failed); the shared Tabs component's inactive text failed AA contrast in light theme (first used by the install guide); the E2E overlay now pins rate limit and research sizes so a hosted-model `.env` can't slow it past timeouts; two settings tests no longer read the local `.env`.

**Commands run:** `uv run ruff check` / `ruff format --check` → clean; `uv run mypy src` → no issues (84 files); `uv run pytest` → `103 passed`; `npm run lint`, `npm run typecheck`, `npm run build` → exit 0; `npm test` → 11 passed; Playwright (see below).

**Playwright:** full suite 14 passed (a11y light + dark incl. the new Skills screens, login a11y, shell, responsive, Bring-your-own); the 4 commission-based tests failed in that run because a Postgres backend crashed and reset mid-run, and passed (`9 passed`) on rerun after the checkpoint-pool fix.

**Known gaps:** E2E on this 8 GB machine is sensitive to memory pressure (host had ~60 MB free during runs; one Postgres backend crashed and reset); a live Gemini run of skill generation and BYO refinement is still to do.
