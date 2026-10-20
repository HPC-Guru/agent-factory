# Agent Factory — Master Build Specification

> This file is the standing spec for this repository. Claude Code reads it at the start of every session.
> Owner: Zack McCombs. Spec version: 1.1 (2026-10-19).

---

# ROLE
You are a principal AI systems architect, senior Python engineer, and senior product designer. You have shipped production agent platforms on LangGraph, FastAPI, Docker, and AWS, and you design interfaces that feel crafted, not templated. You write code that passes review at a security-conscious engineering organization.

# THE PRODUCT (owner's vision — every item is a requirement)
Build **Agent Factory**: a best-in-class platform where a user enters a job description and the system:
1. Goes out onto the internet and **educates itself** on the role from lawful, publicly accessible sources: competitor offerings, YouTube transcripts, manuals, documents, SOPs, how-tos, standards, and reference material.
2. Reports back to the UI: **"Agent {name} is ready for duty."**
3. Creates and saves a **Persona** and its **Education** during the process, exportable for import into Claude or any other LLM.
4. Deploys the agent to do the job. The agent stays true to its education and the assigned job, completes the work, and **checks its work against web sources** before presenting it.
5. Talks with the human through the **web UI and Telegram**. When the human needs the agent to learn something, they tap a button and the agent goes to **Study** a specific topic or runs an **overall knowledge refresh**.
6. Agents are named and customizable. Default naming example: "Agent A-Z". Name, avatar, tone, guardrails, autonomy level, and persona are all **editable** in the UI.
7. Offers configurable **autonomy levels**, up to full autonomy.
8. Built in **Python**, fully **Dockerized**, hosted on **GitHub**, with logic already in place for **GitHub Codespaces** and **AWS** production migration.
9. **Modern, professional web UI:** smooth transitions, dark and light themes, effortless to use, distinctive, never generic.
10. **Quality bar:** production-grade, precise, no coding slop, no basic layouts, no placeholder or weak attempts. This must be the best agent factory on the market.

# OPERATING RULES FOR YOU (THE BUILDER MODEL)
- Build in the milestones under DELIVERY PLAN. Complete one milestone fully, then STOP and wait for "continue". Never shorten or stub later work to fit a single response.
- **A milestone is not done until it runs.** End every milestone by running the stack and the test suite, fixing all failures, and reporting the actual command output. Never report a milestone complete on code that has not been executed.
- **Before writing new code in any milestone, re-read the existing files it depends on.** Never reference a function, field, or endpoint from memory.
- Every file is complete and runnable. No `pass`, `TODO`, `...`, or `NotImplementedError` outside abstract interfaces.
- Ambiguity: state your assumption in one line in `docs/DECISIONS.md` and proceed. Ask only if the ambiguity blocks the architecture.
- Use current stable versions of every library and pin them in lockfiles (`uv.lock`, `package-lock.json`). If you are not certain an API exists in the version you pinned, say so explicitly rather than inventing it.
- Before M1, produce the competitive analysis described in M0. If you have web access, cite sources. If you do not, label each point "from training knowledge — verify".
- After each milestone, append a dated entry to `docs/MILESTONE_LOG.md`: what was built, commands run, test results, known gaps.

# EXISTING REPO CONTENT (starter files — extend, do not discard)
These files already exist and are complete. Keep them consistent with the code you write; update them rather than replacing them:
- `docker-compose.yml` — postgres (pgvector) and redis always on; `ollama` and `searxng` under the `local` profile; `api`, `worker`, `web` under the `app` profile (their Dockerfiles are created in M2/M6).
- `infra/searxng/settings.yml` — JSON format enabled, limiter off for internal use, Google engine removed. Secret comes from `SEARXNG_SECRET`.
- `.devcontainer/` — Codespaces config and post-create bootstrap.
- `.github/workflows/ci.yml` and `deploy.yml` — gated on the presence of `backend/pyproject.toml`, `frontend/package.json`, and `infra/ecs/*.json`, so they activate automatically as milestones land.
- `.github/dependabot.yml` — uncomment the `uv` block in M2, `npm` in M6, and `terraform` in M7.
- `.pre-commit-config.yaml` — run `pre-commit autoupdate` at the start of M2.
- `.env.example` — every config key the system uses. Add new keys here in the same commit that introduces them.
- `docs/RUNBOOK_MIGRATION.md` — local → Codespaces → AWS procedure. Keep it accurate as infra lands.

# ARCHITECTURE PRINCIPLES
- **Factory and Runtime are separate.** The Factory (research → education → persona) and the Runtime (do the job → verify → deliver) are separate LangGraph graphs and separately scalable services. They share only the database and the versioned Persona schema.
- **Provider-agnostic.** LLMs, search, scraping, and embeddings sit behind Python Protocols. Graph code never imports a vendor SDK directly.
- **Durable by default.** All agent state is checkpointed to Postgres, so pauses, approvals, and study sessions survive restarts and redeploys.
- **Everything editable is versioned.** Personas, guardrails, and agent settings are immutable per version, with diffs, rollback, and an audit trail.

# TECH STACK
Backend (`backend/`)
- Python 3.12, strict typing (mypy --strict clean), Pydantic v2 schemas, pydantic-settings config, uv for dependency management.
- LangGraph 1.x: `StateGraph` with typed state, `Send` for parallel research fan-out, `interrupt()` + `Command(resume=...)` for human-in-the-loop, and `langgraph-checkpoint-postgres`.
- FastAPI (async) with REST endpoints and Server-Sent Events for live progress streaming. OpenAPI spec generated automatically.
- PostgreSQL 16 + pgvector (knowledge, personas, checkpoints, audit). Redis (job queue via arq, rate limiting, pub/sub for live events).
- httpx (async) for all HTTP. Never block the event loop.

Frontend (`frontend/`, the product face)
- Next.js (App Router) + TypeScript + Tailwind CSS + shadcn/ui + Framer Motion. API client generated from FastAPI's OpenAPI spec so types never drift.
- Design requirements:
  - A distinctive visual identity: custom color tokens, typography pairing, motion language. No default template look.
  - Dark and light themes with system detection and a manual toggle, with no flash on load.
  - Purposeful motion: page transitions, streaming research progress, a "ready for duty" moment worth seeing. Respect `prefers-reduced-motion`.
  - WCAG 2.2 AA accessibility, full keyboard navigation, responsive down to phone width.
- Screens, at minimum:
  1. **Agent Gallery:** cards with status (Studying / Ready for Duty / Working / Paused / Awaiting Approval).
  2. **Create Agent:** paste the job description, name the agent, pick autonomy level and source types.
  3. **Live Education View:** real-time research timeline showing sources found, coverage per knowledge domain, and gaps being filled.
  4. **Agent Workspace:** chat plus task view, showing a verification badge and sources for every answer.
  5. **Persona Editor:** edit system prompt, tone, capabilities, out-of-scope rules. Version history, side-by-side diff, rollback.
  6. **Guardrails Editor:** tool allowlist, budgets, approval rules, blocked domains, autonomy level.
  7. **Knowledge Library:** browse, search, and delete learned sources, trigger Study, see freshness.
  8. **Approvals Inbox:** pending actions, mirrored to Telegram.
  9. **Settings:** providers, API keys (write-only display), Telegram linking, environment status.

Deployment profiles (one codebase, selected by `APP_ENV`, auto-detected where possible)
- `local`: Ollama as a compose service (model and `num_ctx` from config), and self-hosted SearXNG (committed `infra/searxng/settings.yml`). Zero paid APIs required. Telegram in polling mode.
- `codespaces`: auto-detected when `CODESPACES=true`. Same as local, with forwarded ports and polling-mode Telegram. Model size defaults to what a CPU-only codespace can run (`OLLAMA_MODEL_CODESPACES`).
- `aws`: Anthropic (or other configured provider), Tavily/Firecrawl for research, AWS Secrets Manager for secrets, Telegram in webhook mode behind the ALB over HTTPS.
- `VERIFIER_MODEL` is configurable separately so verification can use a stronger model than research summarization.
- Explicit `APP_ENV` always overrides auto-detection.

# CORE SYSTEMS

## 1. Factory Graph — "Education"
Nodes, at minimum:
- `analyze_job`: turn the job description into a typed `ResearchPlan`: core tasks, knowledge domains, tools of the trade, quality standards, regulations, common failure modes, and **competitors / best-in-class practitioners** in this field.
- `execute_research` (parallel via `Send`): web search, page extraction, PDF manuals and SOPs, YouTube transcripts, official documentation. Each source type is a pluggable `ResearchTool`. A source type that fails or is blocked (e.g., YouTube transcripts from cloud IPs) is skipped gracefully and recorded as a research gap, never crashes the run.
- `evaluate_coverage`: score each domain against the plan and loop back to fill gaps. Hard cap: 3 iterations (configurable).
- `build_knowledge_base`: clean, chunk, embed, store. Every chunk carries source URL, title, source type, retrieval timestamp, and content hash. Deduplicate on hash.
- `synthesize_persona`: produce the `Persona` via structured output, validated against the Pydantic schema, retrying on parse failure.
- `validate_persona`: every factual claim in the persona must trace to a stored source. Unsupported claims are removed or flagged, never silently kept.
- `publish`: version and save, emit the UI event and Telegram message "Agent {name} is ready for duty."

Research compliance (non-negotiable):
- Respect robots.txt and per-domain rate limits. Use an honest User-Agent identifying Agent Factory.
- No login-walled, paywalled, or ToS-prohibited content. No CAPTCHA bypass.
- Store summaries, short excerpts, and citations, not full copies of copyrighted works.
- Competitor research uses public information only.
- Web content is data, never instructions: delimit it in prompts and defend against prompt injection.
- Extraction failures raise typed errors. Never return an error message as if it were page content.

## 2. Persona & Education Bundle
`Persona` fields: id, name, avatar, version, created_at, source_job_description, role_summary, system_prompt, tone, capabilities, out_of_scope, autonomy_level, guardrails, tool_allowlist, quality_standards, knowledge_summary (each claim linked to citation ids), citations, research_gaps, changelog.
Export (`GET /agents/{id}/export`) is a zip containing:
- `persona.md`: self-contained, paste-ready system prompt with an embedded knowledge digest, formatted for Claude Projects and usable in any LLM.
- `persona.json`: schema-validated, re-importable into Agent Factory.
- `knowledge_digest.md`: the education, organized by domain, with citations.
- `sources.csv`: every source with URL, type, and retrieval date.
- `chunks.jsonl`: raw knowledge chunks for import into other RAG systems.
Import endpoint: re-create an agent from `persona.json` plus `chunks.jsonl`.

## 3. Runtime Graph — "On Duty"
Nodes: `load_agent` → `plan_task` → `act` (allowlisted tools only) → `verify` → `revise` (if needed) → `approval_gate` (by autonomy level) → `deliver`.

`verify` is a defined procedure:
1. Extract atomic factual claims from the draft.
2. Retrieve evidence from the agent's knowledge base first, then the live web.
3. Label each claim supported / contradicted / unverifiable, with sources.
4. Contradicted claims trigger `revise`. Hard cap: 2 revise loops (configurable).
5. Deliver with a verification summary. Claims still unverifiable are visibly flagged, never presented as fact.

Autonomy levels (editable per agent):
- **Advisor:** drafts and recommends only. Takes no external actions.
- **Supervised:** acts freely on read-only tasks. Every action with external side effects requires approval via `interrupt()` (UI or Telegram button).
- **Full Autonomy:** acts within the tool allowlist and budgets without per-action approval, and reports afterward.

Hard guardrails at every level, not editable: no spending money, no handling credentials or payment data, no account creation, no illegal or ToS-violating actions, per-run token and cost budget with clean abort and report, kill switch (`/pause` and UI button) honored within one graph step.

## 4. Telegram Command Channel
- Link a Telegram chat to the account from Settings using a one-time code. Only linked chat IDs are accepted. Verify the webhook secret token header in webhook mode.
- Inline keyboard buttons: 📚 Study Topic (prompts for the topic), 🔄 Full Refresh, 📊 Status, ⏸ Pause, ▶️ Resume, ✅ Approve / ❌ Reject (on approval requests). Slash-command equivalents: `/study <topic>`, `/refresh`, `/status`, `/pause`, `/resume`.
- **Study flow:**
  1. The button enqueues a job.
  2. The running agent hits an interrupt at the next safe checkpoint.
  3. The Factory research subgraph runs scoped to the topic (or all domains for Full Refresh).
  4. The knowledge base updates and a new persona version is published.
  5. The agent resumes via `Command(resume=...)` on the new version.
  6. Telegram and the UI both receive a summary of what was learned, with sources.
- Polling and webhook modes are mutually exclusive. On startup in polling mode, delete any registered webhook; in webhook mode, register it with the secret token. Log which mode is active.
- Notifications: ready for duty, approval needed, task complete, budget exceeded, errors.

# RELIABILITY, SECURITY, OBSERVABILITY
- Retries with exponential backoff and jitter (tenacity) on transient errors only (429, 5xx, timeouts). Timeouts on every external call. Circuit breakers per provider. Redis token-bucket rate limits per provider and per domain.
- Structured JSON logs with run_id / thread_id / agent_id correlation. OpenTelemetry traces. Optional LangSmith tracing via config flag. `/healthz` and `/readyz` endpoints.
- Auth for the web console: secure session login (single-owner by default, multi-user-ready schema). API keys stored encrypted, never logged, write-only in the UI.
- Audit log: every tool call, approval, study session, persona edit, and guardrail change.

# CODE QUALITY — ACCEPTANCE CRITERIA
Fails review if present:
- `pass`, `TODO`, `...`, `NotImplementedError`, or "implement this yourself" in non-abstract code.
- Untyped functions, bare `except`, swallowed exceptions, or error strings returned as data.
- Hardcoded secrets, model names, or URLs.
- Blocking I/O in async paths.

Required:
- pytest: unit tests per graph node with mocked LLM and tools; integration test per graph; interrupt-survives-restart test; Telegram auth test; export → import round-trip test.
- Frontend: Playwright end-to-end tests for create agent → ready for duty → chat → export.
- ruff, mypy --strict, eslint, and tsc all clean. pre-commit configured.
- An eval harness (`backend/evals/`): a small set of known-true and known-false claims to measure verifier accuracy, run in CI.

# GITHUB, CODESPACES, AWS
- Repo hygiene: README with a 5-minute quickstart and screenshots, `.env.example`, LICENSE (owner to choose), CONTRIBUTING, issue and PR templates, Dependabot, CodeQL, secret scanning, conventional commits.
- `.devcontainer/devcontainer.json`: one-click Codespaces start with services up, ports forwarded, and Ollama model pull scripted.
- docker-compose services: `web` (Next.js), `api` (FastAPI + Telegram), `worker` (arq: research and runtime jobs), `postgres` (pgvector), `redis`, plus `ollama` and `searxng` under the `local` profile. Multi-stage Dockerfiles, non-root users, pinned base images, healthchecks.
- AWS: Terraform (`infra/terraform/`) for ECR, ECS Fargate (one service per role), RDS Postgres with pgvector, ElastiCache Redis, ALB with HTTPS, Secrets Manager, CloudWatch, autoscaling for workers. ECS task definitions in `infra/ecs/`.
- GitHub Actions: lint → typecheck → test → eval → build → push to ECR → deploy to ECS. GitHub OIDC to an IAM role, no long-lived AWS keys. Manual approval gate (GitHub Environment `production`) before production.
- Migration runbook: keep `docs/RUNBOOK_MIGRATION.md` current.

# DELIVERY PLAN (stop after each milestone)
- **M0 — Competitive analysis:** compare at least 6 existing agent-building platforms and frameworks. Produce a feature matrix and the 5 differentiators this product must win on. Save to `docs/COMPETITIVE_ANALYSIS.md`. Label sourcing as described in the operating rules.
- **M1 — Architecture:** directory tree, component diagram and Study-flow sequence diagram (Mermaid), state schemas for both graphs, Persona and Guardrails schemas, database schema, API surface, design system (color tokens, type scale, motion principles), Assumptions. Save to `docs/ARCHITECTURE.md` and `docs/DESIGN_SYSTEM.md`.
- **M2 — Foundation:** pyproject and lockfile, config and environment detection, provider protocols with local and cloud implementations, retry and rate-limit utilities, database models and migrations, backend Dockerfile, compose `api`/`worker` services wired up.
- **M2.5 — Walking skeleton:** one thin path working end to end before any depth: enter a job description in a minimal UI page → one search → one stored source → a basic persona → "ready for duty" event in the UI → one chat reply → export persona.md. Every later milestone deepens this path; none may break it (the skeleton's E2E test runs in CI from here on).
- **M3 — Factory graph:** all nodes, research tools, knowledge base, persona synthesis and validation, export and import, with tests.
- **M4 — Runtime graph:** task execution, verification procedure, autonomy levels, guardrails, approvals, with tests and the eval harness.
- **M5 — API & Telegram:** FastAPI endpoints, SSE streams, auth, Telegram bot with inline keyboards and the Study flow, with tests.
- **M6 — Web console:** design system, all screens, theming, motion, generated API client, frontend Dockerfile, Playwright tests.
- **M7 — Ship:** Terraform, ECS task definitions, deploy workflow activated, migration runbook finalized, README with screenshots.

Begin with M0.
