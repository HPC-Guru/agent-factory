# Agent Factory — Architecture

Status: implemented (M1–M7). This document describes the system as built; where it and the code
disagree, the code wins and this file is a bug. Companion documents: [`DESIGN_SYSTEM.md`](DESIGN_SYSTEM.md),
[`DECISIONS.md`](DECISIONS.md), [`RUNBOOK_MIGRATION.md`](RUNBOOK_MIGRATION.md).

## 1. Shape of the system

Two LangGraph graphs, deliberately separate, sharing only Postgres and the versioned Persona schema:

- **Factory** ("Education"): job description → research plan → parallel research → coverage loop →
  knowledge base → persona → claim validation → publish.
- **Runtime** ("On Duty"): task → plan → act (allowlisted tools) → verify claims → revise → approval
  gate → deliver.

Both run in the **worker** (arq) and checkpoint every step to Postgres
(`langgraph-checkpoint-postgres`), so pauses, approvals and study sessions survive restarts and
redeploys. The **API** (FastAPI) enqueues work, serves REST and Server-Sent Events, and hosts the
Telegram bot. The **web console** (Next.js) talks only to its own origin; a route-handler proxy
forwards `/api/*` to the API.

```mermaid
flowchart LR
  subgraph Browser
    UI[Web console<br/>Next.js App Router]
  end
  subgraph web[web container]
    Proxy["/api/* proxy<br/>route handler"]
  end
  subgraph api[api container]
    REST[FastAPI REST + SSE]
    Bot[Telegram bot<br/>polling or webhook]
  end
  subgraph worker[worker container]
    Factory[Factory graph]
    Runtime[Runtime graph]
  end
  PG[(Postgres 16<br/>pgvector + checkpoints)]
  RD[(Redis<br/>queue · pub/sub · rate limits)]
  LLM{{LLM provider<br/>Ollama · Anthropic · OpenAI-compatible}}
  EMB{{Embeddings<br/>Ollama · Voyage}}
  SRCH{{Search<br/>SearXNG · Tavily}}
  WEB{{Public web<br/>robots.txt respected}}
  TG{{Telegram Bot API}}

  UI -- same-origin HTTPS + SSE --> Proxy --> REST
  REST -- enqueue --> RD
  RD -- jobs --> worker
  Factory & Runtime -- checkpoints, data --> PG
  REST -- reads/writes --> PG
  Factory & Runtime -- publish events --> RD -- live events --> REST
  Factory & Runtime --> LLM & EMB & SRCH & WEB
  Bot <--> TG
  Bot -- enqueue / decide --> RD
```

## 2. Directory tree

```
agent-factory/
├── backend/                     Python 3.12, uv, mypy --strict
│   ├── src/agent_factory/
│   │   ├── api/                 FastAPI app, deps (auth, CSRF), routes/, schemas (OpenAPI source)
│   │   ├── db/                  SQLAlchemy models, async session, Alembic migrations
│   │   ├── factory/             Factory graph + prompts
│   │   ├── runtime/             Runtime graph, guardrails, tool catalog, prompts
│   │   ├── research/            ResearchTool implementations, compliant fetcher, untrusted-content fencing
│   │   ├── knowledge/           chunking + pgvector knowledge store
│   │   ├── personas/            versioning, export bundle, import, rendering
│   │   ├── providers/           Protocols + Ollama/Anthropic/OpenAI-compatible LLMs, embeddings, search, extraction
│   │   ├── telegram/            Bot API client, bot handler, notifier
│   │   ├── schemas/             Pydantic domain schemas (persona, research, runtime, events)
│   │   ├── engine.py            drives graphs, maps interrupts → statuses, resumes threads
│   │   ├── worker.py            arq worker settings and jobs
│   │   ├── events.py audit.py   event bus (persist + pub/sub) and audit log
│   │   ├── resilience.py        retries w/ jitter, circuit breakers, Redis token buckets
│   │   └── config.py            all settings + APP_ENV detection
│   ├── tests/                   pytest (unit per node, integration per graph, restart, Telegram, bundle)
│   │   └── e2e_providers.py     deterministic Ollama/SearXNG/web doubles for end-to-end tests
│   └── evals/                   verifier accuracy eval (claims.jsonl + run.py)
├── frontend/                    Next.js 16, TypeScript, Tailwind 4, shadcn/ui, Motion
│   ├── src/app/                 routes: login, (console)/…, api/[...path] proxy, healthz
│   ├── src/components/          agent/, education/, workspace/, versions/, shell/, form/, ui/
│   ├── src/lib/                 api/ (generated schema + typed client + queries), education, diff, theme…
│   └── e2e/                     Playwright: skeleton, editors, shell, a11y (axe), responsive
├── infra/
│   ├── terraform/               AWS: VPC, ECR, ECS Fargate, RDS pgvector, ElastiCache, ALB, Secrets Manager
│   ├── ecs/                     task definition templates (api, worker, web)
│   └── searxng/settings.yml
├── docker-compose.yml           postgres, redis; ollama+searxng (local); api, worker, web (app)
├── docker-compose.e2e.yml       E2E overlay: provider doubles replace the network edges
└── .github/workflows/           ci.yml (lint → typecheck → test → eval → e2e → build), deploy.yml, codeql.yml
```

## 3. Factory graph

```mermaid
flowchart TD
  S((start)) --> A[analyze_job<br/>ResearchPlan]
  A -- Send × tasks --> R[execute_research<br/>one ResearchTool × query]
  R --> C{evaluate_coverage}
  C -- gaps & pass < max --> R
  C -- covered or cap reached --> K[build_knowledge_base<br/>clean · chunk · embed · dedupe]
  K --> P[synthesize_persona<br/>structured output, retried]
  P --> V[validate_persona<br/>every claim → stored source]
  V --> U[publish<br/>new version · event · Telegram]
  U --> E((end))
```

- **Fan-out.** `analyze_job` (and each coverage pass) emits one `Send("execute_research", …)` per
  (domain × query × source type). Results merge through `Annotated[list, operator.add]` reducers.
- **Research tools** (`research/tools.py`): web, docs, PDF, YouTube transcript — each a
  `ResearchTool`. A blocked or failing source type is recorded as a `ResearchGap`
  (`GapReason`), never an exception that ends the run.
- **Coverage loop.** Each domain is scored by an LLM judge; below `RESEARCH_COVERAGE_THRESHOLD`
  produces follow-up queries. Hard cap `RESEARCH_MAX_COVERAGE_LOOPS` (default 3).
- **Knowledge base.** Chunks carry source URL, title, type, retrieval time and SHA-256 content
  hash; duplicates are merged on hash.
- **Validation.** Claims are batch-judged against their cited evidence; unsupported claims are
  removed and recorded in the event and changelog, never silently kept.
- **Study / refresh** reuse the same graph with `kind=study|refresh` (scoped to a topic or to all
  domains) and publish a delta persona version.
- **Kill switch.** Every node calls `_gate`, which `interrupt()`s if the agent is paused.

### FactoryState

| Field | Type | Notes |
|---|---|---|
| `agent_id`, `research_run_id`, `kind`, `topic` | str | run identity; `kind` ∈ initial/study/refresh |
| `iteration` | int | coverage pass (1-based) |
| `plan` | `ResearchPlan` (dict) | role, tasks, domains, tools, standards, regulations, failure modes, competitors |
| `pending_tasks` | list | research tasks for the next fan-out |
| `findings`, `gaps`, `attempted_queries` | list (`operator.add`) | merged from parallel branches |
| `coverage` | list | per-domain score, sources, missing topics |
| `citations`, `new_citation_ids` | list | citation ids `S1…` → stored sources |
| `persona`, `new_claim_ids`, `removed_claims`, `persona_changed`, `learned_summary` | — | synthesis + validation output |

## 4. Runtime graph

```mermaid
flowchart TD
  S((start)) --> L[load_agent<br/>persona + guardrails]
  L --> PL[plan_task<br/>in scope?]
  PL -- out of scope --> D
  PL --> A[act<br/>allowlisted tools only]
  A --> V[verify<br/>claims → KB → web]
  V -- contradicted & loops < 2 --> R[revise]
  R --> V
  V --> G[approval_gate<br/>by autonomy level]
  G --> D[deliver<br/>answer + verification summary]
  D --> E((end))
```

**`verify`** (the procedure the spec defines): extract atomic claims → retrieve evidence from the
agent's knowledge first, then the live web → label each *supported / contradicted / unverifiable*
with evidence → contradicted claims trigger `revise` (cap `VERIFY_MAX_REVISE_LOOPS`, default 2) →
deliver with a `VerificationReport`; unverifiable claims are shown flagged in the UI.

**Autonomy** (`runtime/guardrails.py`): *Advisor* returns every proposed action as a
recommendation; *Supervised* executes read-only tools freely and `interrupt()`s for anything with
external side effects (approval in the UI or Telegram); *Full* acts within the allowlist and
budgets, with `require_approval_for` forcing approval on named tools. Hard guardrails (no spending,
no credentials or payment data, no account creation, no illegal/ToS-violating actions, per-run
token and cost budget, kill switch within one step) are enforced in code at every level and are
not part of the editable `Guardrails` document.

### RuntimeState

| Field | Notes |
|---|---|
| `agent_id`, `task_run_id`, `conversation_id`, `user_input`, `history` | task identity and context |
| `persona_version`, `persona`, `guardrails` | pinned at `load_agent`; refreshed by the gate after a study |
| `plan`, `evidence`, `tool_log`, `draft`, `proposed_actions` | working state |
| `verification`, `revise_count` | verification report and loop counter |
| `approval_ids`, `outcomes` | approvals raised; executed/recommended/blocked actions |
| `usage` | tokens and cost against the run budget |

## 5. Study flow

```mermaid
sequenceDiagram
  autonumber
  actor Owner
  participant TG as Telegram / Web UI
  participant API
  participant Q as Redis (arq)
  participant W as Worker
  participant RT as Runtime thread
  participant FG as Factory graph
  participant DB as Postgres

  Owner->>TG: 📚 Study Topic → "year-end close"
  TG->>API: POST /agents/{id}/study {topic}
  API->>DB: research_run(kind=study, queued) + audit
  API->>Q: enqueue run_research
  Note over RT: a running task reaches the next safe checkpoint
  RT->>DB: _gate sees active study run
  RT-->>W: interrupt(reason=study) — checkpointed
  W->>FG: run Factory scoped to topic
  FG->>DB: new sources + chunks, persona vN+1 (validated)
  FG->>API: event study.completed (pub/sub)
  API-->>TG: summary of what was learned, with sources
  W->>Q: enqueue resume_agent
  W->>RT: Command(resume=…) on persona vN+1
  RT->>DB: task continues and delivers
```

## 6. Persona and guardrails

`PersonaContent` (`schemas/persona.py`): name, avatar, role summary, system prompt, tone,
capabilities, out-of-scope, quality standards (each with citation ids), knowledge summary (claims
with citation ids), citations, research gaps, changelog. Autonomy level, guardrails and tool
allowlist live in the separately versioned `Guardrails` document so either can change without the
other. Both are **immutable per version** (`persona_versions`, `guardrails_versions`); edits and
rollbacks publish a new version (rollback is forward-only), each with author, note and audit entry.
The API serves field-level diffs for personas; the console diffs guardrails client-side.

**Export bundle** (`GET /api/agents/{id}/export`, zip): `persona.md` (paste-ready system prompt with
knowledge digest), `persona.json` (schema-validated, re-importable), `knowledge_digest.md`,
`sources.csv`, `chunks.jsonl`, `README.md`. **Import** (`POST /api/agents/import`) accepts the zip or
`persona.json` + `chunks.jsonl`.

### Skills and bring-your-own

After an agent's **initial** education the worker runs `generate_skills` (`skills/generator.py`).
For each core task of the research plan it retrieves the agent's most relevant knowledge, labels it
with the persona's citation ids, asks for a `SkillDraft` from that evidence only, and normalises it
to the Agent Skills rules (name ≤64 `[a-z0-9-]`, no "claude"/"anthropic"; description ≤200
characters, no XML). Unknown citations are dropped. Names are unique across the owner's library
(clashes get the agent's suffix). Each skill is stored as an immutable `skill_versions` row.

`skills/render.py` turns a skill into a folder: `SKILL.md` (frontmatter with license and provenance
metadata — publisher, source agent, role, persona and skill version, dates, origin — and a workflow
checklist with `[S#]` citations), `references/knowledge.md` and `references/sources.md`. Zips put the
folder at the root, as claude.ai's upload expects; library zips add a README index and install guide.
Exports contain the model's own procedure and cited statements, never copied source text.

**Bring your own** (`skills/byo.py`): `POST /api/skills/import/preview` parses a persona file
(Agent Factory `persona.json`, other JSON, Markdown or text) and `SKILL.md` files or zips of skill
folders, repairs names and descriptions, and returns a `Seed` with warnings; nothing is stored.
`POST /api/agents` with that seed stores it on the agent and saves each skill as version 1
(`origin=imported`, original markdown and reference files kept). The Factory's planner must cover
every imported skill's task, and persona synthesis treats the owner's persona as authoritative for
tone, scope and method — but never as evidence. Skill generation then refines each imported (or
previously refined) skill under the same name into the next version (`origin=refined`) and only
writes new skills for core tasks the imports don't cover.

## 7. Database

PostgreSQL 16 with pgvector. Migrations: Alembic under an advisory lock (safe with several API
replicas); LangGraph checkpointer tables are created by `agent-factory migrate`.

| Table | Purpose |
|---|---|
| `users`, `user_sessions` | owner account (multi-user-ready), HMAC-digested session tokens |
| `agents` | identity, status, pause flag, current persona/guardrails version, research plan |
| `persona_versions`, `guardrails_versions` | immutable versions with author and change note |
| `skill_versions` | immutable Agent Skill versions per agent and name; `retired_at` hides a name from the library |
| `research_runs` | initial/study/refresh runs, coverage, gaps, learning summary, usage |
| `sources`, `chunks` | knowledge base; `chunks.embedding vector`, content hash dedupe |
| `conversations`, `messages` | chat history; assistant messages carry the verification report and actions |
| `task_runs`, `approvals` | runtime runs with step log; pending/decided approvals (UI or Telegram) |
| `events` | persisted event stream (SSE replay with `Last-Event-ID`) |
| `audit_log` | every tool call, approval, study request, persona/guardrail edit, credential change |
| `provider_credentials` | API keys, AES-GCM encrypted, write-only |
| `telegram_links`, `telegram_link_codes` | linked chats and one-time link codes |
| `checkpoint*` | LangGraph checkpointer tables |

## 8. API surface

OpenAPI is generated by FastAPI (`agent-factory openapi`), committed as `frontend/openapi.json`,
and compiled into the console's types (`npm run gen:api`). CI fails if either drifts.

| Area | Endpoints |
|---|---|
| Health | `GET /healthz`, `GET /readyz` |
| Auth | `GET /api/auth/state`, `POST /api/auth/setup`, `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me` |
| Agents | `GET/POST /api/agents`, `GET/DELETE /api/agents/{id}`, `POST …/pause`, `POST …/resume`, `POST …/study`, `GET …/research`, `GET …/export`, `POST /api/agents/import` |
| Persona | `GET/PUT …/persona`, `GET …/persona/versions[/{v}]`, `GET …/persona/diff?from&to`, `POST …/persona/rollback` |
| Guardrails | `GET/PUT …/guardrails`, `GET …/guardrails/versions`, `POST …/guardrails/rollback`, `GET /api/policy` |
| Knowledge | `GET …/knowledge/sources`, `DELETE …/knowledge/sources/{sid}`, `GET …/knowledge/search`, `GET …/knowledge/stats` |
| Skills | `GET /api/skills[?q]`, `GET /api/skills/download`, `POST /api/skills/import/preview`, `GET …/skills`, `POST …/skills/generate`, `GET …/skills/download`, `GET/PUT/DELETE …/skills/{name}`, `GET …/skills/{name}/versions/{v}`, `POST …/skills/{name}/rollback`, `GET …/skills/{name}/download` |
| Work | `GET …/conversations`, `POST …/messages`, `GET /api/conversations/{cid}/messages`, `GET /api/task-runs/{tid}`, `GET …/task-runs` |
| Approvals & audit | `GET /api/approvals`, `POST /api/approvals/{aid}/decision`, `GET /api/audit` |
| Settings | `GET /api/settings`, `GET/PUT/DELETE /api/settings/credentials[/{name}]`, `POST /api/settings/telegram/link-code`, `GET/DELETE /api/settings/telegram/links[/{id}]` |
| Events (SSE) | `GET …/events` (per agent), `GET …/events/history[?run_id]`, `GET /api/events` (global) |
| Telegram | `POST /telegram/webhook` (secret-token header verified; webhook mode only) |

Cookie-authenticated writes must send `X-Requested-With: agent-factory` (CSRF guard).

## 9. Events

Persisted to `events` and published on Redis pub/sub; the SSE endpoint replays from
`Last-Event-ID`/`after` then streams live, with keep-alives. Types: `research.started|plan|source|
gap|skipped|coverage|knowledge_built|failed`, `persona.synthesized|validated|updated`,
`guardrails.updated`, `agent.ready|status`, `study.completed`, `skills.started|generated|failed`, `task.started|step|verification|
approval_required|completed|failed`, `budget.exceeded`.

## 10. Deployment profiles

| | `local` | `codespaces` | `aws` |
|---|---|---|---|
| Detection | default | `CODESPACES=true` | `APP_ENV=aws` |
| LLM | Ollama (`OLLAMA_MODEL`) | Ollama (`OLLAMA_MODEL_CODESPACES`) | Anthropic, or any OpenAI-compatible endpoint |
| Search / extract | SearXNG / builtin | SearXNG / builtin | Tavily / Firecrawl |
| Secrets | `.env` | Codespaces secrets | AWS Secrets Manager → ECS task env |
| Telegram | polling | polling | webhook behind the ALB (secret token) |

Explicit `APP_ENV` always overrides detection. `VERIFIER_MODEL` can be stronger than
`RESEARCH_MODEL`.

## 11. Reliability, security, observability

- tenacity retries with exponential backoff + jitter on transient errors only (429, 5xx, timeouts);
  per-provider circuit breakers; Redis token buckets per provider and per research domain.
- Research fetcher: honest User-Agent, robots.txt (Protego), per-domain rate limit, SSRF guard (no
  private hosts), size caps; extraction failures are typed errors.
- Web content is data: fenced in `<untrusted_content>` with delimiter neutralisation.
- Sessions: Argon2 passwords, HMAC-digested tokens, `HttpOnly` + `SameSite=Lax` cookie (`Secure` on
  HTTPS), login rate limit. Credentials AES-GCM encrypted, never logged, write-only in the UI.
- structlog JSON logs with `run_id`/`thread_id`/`agent_id`; OpenTelemetry traces (OTLP); optional
  LangSmith; `/healthz` + `/readyz`; container healthchecks for all three roles.

## 12. Assumptions

Recorded with dates in [`DECISIONS.md`](DECISIONS.md). The ones that shape the architecture:
single owner per deployment (schema is multi-user-ready); the console renders client-side behind
the session check; E2E tests replace only the network edges; verification uses the agent's
knowledge before the live web.
