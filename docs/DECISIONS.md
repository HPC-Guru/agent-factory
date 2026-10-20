# Decision Log

One line per decision or assumption: date, decision, reason. Newest at the bottom.

| Date | Decision | Reason |
|---|---|---|
| 2026-10-19 | Web console in Next.js + shadcn/ui + Framer Motion instead of Chainlit | Editable agents, guardrails, personas, and a distinctive design need a full app; Chainlit is a chat UI and has been community-maintained since May 2025 |
| 2026-10-19 | Self-hosted SearXNG + Ollama for local/Codespaces; paid APIs only in the `aws` profile | Zero-cost development; same code via provider protocols |
| 2026-10-19 | Google engine removed from SearXNG | Rate-limits and CAPTCHAs scrapers quickly |
| 2026-10-19 | GitHub OIDC for AWS deploys; no long-lived keys | Standard least-privilege practice |
| 2026-10-19 | arq for the job queue | Async-native, Redis already in the stack |
| 2026-10-19 | Terraform for AWS IaC | Owner's background; broad ecosystem; Dependabot supports it |
| 2026-10-19 | Walking skeleton (M2.5) before depth | Surfaces integration failures early |
| 2026-10-19 | License left for owner to choose | Licensing is a business decision |
| 2026-10-19 | M0 compares 10 platforms (OpenAI, Copilot Studio, Gemini Enterprise, AgentCore, LangSmith Agent Builder, CrewAI AMP, Relevance AI, Lindy, Dify, n8n) | Covers hyperscaler, framework-platform, no-code and self-hosted alternatives a buyer would weigh |
| 2026-10-19 | Agent Skills (`SKILL.md`) export proposed as an addition to the export bundle; **not adopted pending owner approval** | Open standard reported across Claude, Codex, Copilot, Cursor, Gemini CLI; it is a scope addition, not an ambiguity |
| 2026-10-19 | MCP servers as a tool source and scheduled runs flagged as table stakes for M1 to address | Present across reviewed competitors; not explicit in spec v1.1 |
| 2026-10-19 | Build continues through M1–M7 without per-milestone stops | Owner instruction "complete full build"; every milestone is still run and tested |
| 2026-10-19 | Added an `openai_compatible` LLM provider (`OPENAI_COMPAT_BASE_URL`, `OPENAI_COMPAT_API_KEY`, `OPENAI_COMPAT_STRUCTURED_MODE`) | Owner pointed to free hosted LLM tiers (Groq, Gemini, Mistral, OpenRouter); all expose the OpenAI Chat Completions format, and CPU-only machines can't run 8B models at usable speed |
| 2026-10-19 | Shared/"free" third-party API-key lists are not supported or documented | Such keys are typically leaked or resold; using them breaks provider terms and routes agent data through credentials the owner doesn't control |
| 2026-10-19 | E2E tests replace only the network edges (LLM, embeddings, search, web pages) with `backend/tests/e2e_providers.py` via `docker-compose.e2e.yml` | Deterministic, offline, fast; the real API, worker, graphs, database and web console run unchanged |
| 2026-10-19 | Browser reaches the API through a same-origin Next.js route-handler proxy reading `API_INTERNAL_URL` at runtime | First-party session cookie, SSE streams pass through, and one web image works in every environment (rewrites are fixed at build time) |
| 2026-10-19 | "Framer Motion" is used via its current package name, `motion` (`motion/react`) | Framer Motion was renamed to Motion; same library and API |
| 2026-10-19 | M1 documents (`ARCHITECTURE.md`, `DESIGN_SYSTEM.md`) written after M2–M5 code existed and describe the system as built | The previous session went straight from M0 to code; documenting the real system beats a speculative design |
| 2026-10-19 | Console renders client-side behind a session check; `(console)` layout sets `instant = false` and `instantInsights.validationLevel = "manual-warning"` | Every screen is authenticated, live data; Next 16's instant-navigation validation targets prerenderable routes |
| 2026-10-19 | Own no-flash theme script + `useSyncExternalStore` store instead of `next-themes` | Follows the Next 16 "preventing flash before hydration" guidance; one less dependency |
| 2026-10-19 | Visual identity "Field Manual": Fraunces / Schibsted Grotesk / JetBrains Mono, OKLCH tokens, single ember signal colour with ink text on it | Distinctive, non-template look; ink-on-ember keeps AA contrast where white text would fail |
| 2026-10-19 | The Ready-for-Duty moment is derived from run state (agent.ready within 10 min, not yet dismissed this session), not only from a live event | Fast providers finish research before the page subscribes; the event then arrives with history and the moment was missed |
| 2026-10-19 | Event history endpoint gained an optional `run_id` filter | The Education view loads one run's timeline exactly instead of scanning mixed agent events |
| 2026-10-19 | Accessibility is enforced by axe-core (WCAG 2.2 A/AA tags) on every screen in both themes in CI | Turns the WCAG requirement into a regression test; it caught two real contrast issues and one invalid list structure |
| 2026-10-19 | `infra/ecs/*.json` is the single source for task definitions: Terraform renders it with `templatefile()`, the deploy workflow with `envsubst` from repository variables Terraform outputs | No drift between first-apply and deploy-time task definitions |
| 2026-10-19 | Two Secrets Manager secrets: `infra` (Terraform-managed URLs and keys) and `providers` (created empty, filled by the operator, ignored by Terraform after creation) | Third-party API keys never live in Terraform state |
| 2026-10-19 | AWS defaults: Valkey 8.0 on ElastiCache, single NAT gateway, single-AZ RDS (variables flip both) | Lowest standing cost for production testing; resilience is a variable change |
| 2026-10-19 | Telegram webhook is the only path the ALB routes to the API; everything else goes to the console, which proxies `/api/*` | Smallest public surface for the API |
| 2026-10-19 | `terraform test` with mocked providers runs in CI | Validates the real wiring (task definitions, secrets, routing, OIDC trust) without an AWS account |
| 2026-10-19 | Deploy builds, pushes and rolls out in one job inside the `production` environment | The OIDC role trusts only that environment, so nothing touches AWS before approval |
| 2026-10-19 | Visual identity replaced by the owner's brand kit "The Precision Matrix" (2D + 3D): Montserrat / Plus Jakarta Sans / Martian Mono, Platinum · Electric Violet · Ice Blue · Obsidian · Charcoal Slate | Owner supplied the kit; supersedes the earlier "Field Manual" identity (row above) |
| 2026-10-19 | Logo artwork is cut from the kit sheets by `docs/brand/extract_brand_assets.py` (annotation removal + luminance key), not redrawn | The owner chose "use your logo files"; the sheets are the only source of the artwork |
| 2026-10-19 | Filled buttons/badges use `#7C3AED`; `#8B5CF6` is kept for glows, nodes and meters; light-theme status text uses deeper tones | White on `#8B5CF6` is 4.2:1 (fails AA); axe audits enforce this |
| 2026-10-19 | The kit's 3D animation/material spec (FBX/OBJ/glTF meshes, PBR shaders) is not used in the web UI | No mesh files were supplied; the console uses the rendered kit artwork instead |
| 2026-10-19 | Agent Skills export adopted (supersedes the "not adopted pending approval" row) | Owner asked for job tasks as skills that integrate with Claude and other LLMs, and for a company skills library as owned IP |
| 2026-10-19 | Skill descriptions capped at 200 characters and names validated against the strictest of the open spec and Claude's rules | claude.ai's upload limit is stricter than the open spec's 1024; one export then works everywhere |
| 2026-10-19 | Skill names are unique across the owner's whole library; clashes get the agent's suffix | Library zips hold one folder per skill, and installed skills are addressed by name |
| 2026-10-19 | Every exported `SKILL.md` carries license (`SKILLS_LICENSE`, default "Proprietary") and provenance metadata | Records ownership and lineage of the skills as company IP |
| 2026-10-19 | Skills are generated automatically after the initial education only; later runs are on demand | Keeps study runs fast and lets the owner decide when skills change |
| 2026-10-19 | Bring-your-own material is guidance, not evidence: it steers the plan and the persona's tone/scope, but factual claims still need researched sources | Keeps the citation guarantee while honouring the owner's existing work |
| 2026-10-20 | Imported skills keep their name and become version 1; refinement writes version 2 (`origin=refined`); imported originals can't be edited in the form until refined | The owner sees exactly what the education changed in the diff; the structured editor can't represent arbitrary markdown |
| 2026-10-20 | `docker-compose.e2e.yml` pins provider rate limit and research sizes to defaults | A hosted-model `.env` (e.g. Gemini free tier at 12 requests/min) otherwise slows the deterministic stack past test timeouts |
| 2026-10-20 | Local Redis moved from 7 to 8 (`redis:8-alpine`); AWS keeps ElastiCache Valkey | Dependabot update; backend suite (queue, pub/sub events, rate limits) passed on Redis 8.10. Redis 8 adds an AGPLv3 licence option to RSALv2/SSPLv1; internal use is unaffected |
| 2026-10-20 | Dependabot groups minor/patch updates together and major upgrades separately (npm and uv) | One breaking major (TypeScript 7, ESLint 10) was blocking a safe React patch in a single grouped PR |
| 2026-10-20 | CodeQL keeps results as a SARIF artifact with a findings summary instead of uploading to code scanning | Code scanning on a private personal repo needs GitHub Code Security; switch `upload` back to `always` if it is enabled |
