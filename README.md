# Agent Factory

Describe a job. Agent Factory researches the role from lawful public sources — manuals, standards,
SOPs, documentation, how-tos, transcripts — builds a cited knowledge base, writes a persona, and
reports back: **"Agent A is ready for duty."** The agent then does the work, checks every factual
claim against its sources before you see it, and takes study orders from you in the console or on
Telegram.

![The Ready-for-Duty moment](docs/screenshots/ready-for-duty.png)

| Workspace: every answer verified, with sources | Persona: versioned, diffed, restorable |
|---|---|
| ![Workspace](docs/screenshots/workspace-light.png) | ![Persona history](docs/screenshots/persona-diff.png) |
| **Live education: plan, sources, coverage, gaps** | **Guardrails: autonomy, tools, budgets** |
| ![Education](docs/screenshots/education.png) | ![Guardrails](docs/screenshots/guardrails-dark.png) |

<sub>Screenshots come from the deterministic end-to-end stack (`docker-compose.e2e.yml`), so the
sources shown are fixtures, not real web pages.</sub>

## What it does

- **Self-education with citations.** A LangGraph *Factory* plans the role's knowledge domains,
  fans out research in parallel (web, docs, PDFs, YouTube transcripts), loops until each domain is
  covered (max 3 passes), and validates that every persona claim traces to a stored source.
- **Verified answers.** The *Runtime* graph extracts each factual claim from a draft, checks it
  against the agent's knowledge and then the live web, revises contradictions, and shows what is
  supported, contradicted or unverifiable — never presenting unchecked claims as fact.
- **Autonomy you choose.** Advisor (drafts only), Supervised (asks before side effects), or Full
  Autonomy within an allowlist and budgets. Hard guardrails — no spending, no credentials, no
  account creation, a kill switch — apply at every level.
- **Study on command.** 📚 *Study topic* or 🔄 *Full refresh* from the console or Telegram; a
  running task pauses at the next safe checkpoint and resumes on the new persona version.
- **Skills your business owns.** Each core task of the job becomes an Agent Skill (`SKILL.md`
  folder with cited references) that installs in Claude, Claude Code, the Claude API or any
  SKILL.md-compatible tool. Every skill is versioned, editable and stamped with provenance and
  your license; the **Skills library** collects them across all agents.
- **Bring your own.** Start an agent from an existing persona file and `SKILL.md` files or zips.
  The education plans its research around them, keeps your persona's intent, and refines each
  skill into a cited version 2 — your original stays as version 1 to compare.
- **Portable.** Export any agent as a zip — paste-ready `persona.md`, `persona.json`,
  `knowledge_digest.md`, `sources.csv`, `chunks.jsonl` — and import it back.
- **Yours to run.** Free and local (Ollama + SearXNG), Codespaces, or AWS (ECS Fargate) from one
  codebase.

## Quickstart (5 minutes)

Requirements: Docker with Compose v2, `openssl`, `curl`.

```bash
git clone <your-repo-url> agent-factory && cd agent-factory
bash scripts/bootstrap.sh     # creates .env with generated secrets
bash scripts/dev-up.sh        # builds and starts everything, pulls models, waits for health
```

Open **http://localhost:3000**, create the owner account, and describe a job.

### No GPU? Use a hosted model

Running an 8B model on a CPU-only laptop is slow. Any OpenAI-compatible endpoint works — including
free tiers from Groq, Google Gemini, Mistral or OpenRouter. Use your own key. In `.env`:

```bash
LLM_PROVIDER=openai_compatible
OPENAI_COMPAT_BASE_URL=https://api.groq.com/openai/v1      # or your provider's /v1 base URL
OPENAI_COMPAT_API_KEY=<your key>
RESEARCH_MODEL=<model id from your provider>
PROVIDER_RATE_PER_MINUTE=25                                  # match your tier's limit
```

Embeddings stay local (`nomic-embed-text` runs fine on CPU); `dev-up.sh` then skips the large chat
model. If a provider rejects JSON-schema output, set `OPENAI_COMPAT_STRUCTURED_MODE=json_object`.

**Tested with Google Gemini's free tier** (`OPENAI_COMPAT_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai`):
use Flash-Lite models — `RESEARCH_MODEL=gemini-flash-lite-latest`, `VERIFIER_MODEL=gemini-3.5-flash-lite`,
`AGENT_MODEL=gemini-flash-lite-latest`, `PROVIDER_RATE_PER_MINUTE=12`. On a free key, regular Flash
allowed only 20 requests, which one education run exhausts. A real education took about 5½ minutes
and a verified answer about a minute. Check your usage at https://ai.dev/rate-limit.

### Try it without any model at all

The end-to-end stack swaps only the network edges (LLM, search, web pages) for deterministic
fixtures, so the whole product runs offline in seconds:

```bash
docker compose -f docker-compose.yml -f docker-compose.e2e.yml --profile app up -d --build --wait
cd frontend && npm ci && npx playwright install chromium && npm run test:e2e
```

## Deployment profiles

| Profile | LLM | Search | Telegram | Secrets |
|---|---|---|---|---|
| `local` | Ollama, or any OpenAI-compatible endpoint | SearXNG | polling | `.env` |
| `codespaces` | Ollama (small model) or hosted | SearXNG | polling | Codespaces secrets → `.env` |
| `aws` | Anthropic or OpenAI-compatible | Tavily / Firecrawl | webhook (HTTPS via ALB) | AWS Secrets Manager |

`APP_ENV` selects the profile; when blank, Codespaces is detected automatically, otherwise `local`.
`VERIFIER_MODEL` can be stronger than `RESEARCH_MODEL`. Moving to AWS:
[`docs/RUNBOOK_MIGRATION.md`](docs/RUNBOOK_MIGRATION.md).

## Repository map

| Path | What it is |
|---|---|
| `backend/` | Python 3.12 · FastAPI · LangGraph · SQLAlchemy/pgvector · arq · Telegram bot |
| `frontend/` | Next.js 16 · TypeScript · Tailwind 4 · shadcn/ui · Motion · Playwright |
| `infra/terraform/` | AWS: VPC, ECR, ECS Fargate, RDS Postgres + pgvector, ElastiCache, ALB/HTTPS, Secrets Manager, CloudWatch, GitHub OIDC |
| `infra/ecs/` | Task definitions shared by Terraform and the deploy workflow |
| `docker-compose*.yml` | Local stack; E2E overlay with provider doubles |
| `.github/workflows/` | CI (lint → typecheck → test → eval → E2E → build), deploy (OIDC, manual approval), CodeQL |
| `docs/` | [Architecture](docs/ARCHITECTURE.md) · [Design system](docs/DESIGN_SYSTEM.md) · [Decisions](docs/DECISIONS.md) · [Milestones](docs/MILESTONE_LOG.md) · [Competitive analysis](docs/COMPETITIVE_ANALYSIS.md) · [Runbook](docs/RUNBOOK_MIGRATION.md) |

## Quality gates

Every change runs: ruff, `mypy --strict`, pytest (unit per graph node, integration per graph,
interrupt-survives-restart, Telegram auth, export→import round trip), the verifier eval, OpenAPI
contract check, ESLint, Prettier, `tsc`, Vitest, Playwright E2E (create → ready for duty → verified
chat → export, editors, Study, keyboard, phone width) and axe-core WCAG 2.2 AA audits of every
screen in both themes, plus `terraform validate` and an offline `terraform test`.

## License

Licensed under the [Apache License 2.0](LICENSE) — Copyright 2026 McCombs Enterprise LLC.

The license covers this source code. Skills and personas that your agents generate are *your*
output, not covered by this license; they are stamped with whatever you set in `SKILLS_LICENSE`
(default `Proprietary`).

Security issues: see [SECURITY.md](SECURITY.md) — please report privately, not in a public issue.
