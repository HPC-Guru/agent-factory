# Competitive Analysis — M0

> Prepared 2026-10-19 for Agent Factory spec v1.1. Research was done with live web search on this date.
> **Sourcing labels:** a bracketed tag like `[S3]` links to the source list at the bottom. **(secondary)** marks a third-party source (blog, review site, news summary) that was not confirmed against vendor docs. **(TK)** marks a point from training knowledge that was not re-checked on the web; verify it before relying on it.
> **Matrix caution:** "—" means *not found in the sources reviewed*, not *proven absent*. Vendors ship monthly; re-check any cell before using it in external material.

---

## 1. Scope

Ten platforms across three categories, chosen because a buyer evaluating Agent Factory would plausibly evaluate them instead:

| Category | Platforms |
|---|---|
| Hyperscaler / suite agent builders | OpenAI (AgentKit Agent Builder → Workspace Agents), Microsoft Copilot Studio, Google Gemini Enterprise Agent Platform, Amazon Bedrock AgentCore |
| Agent frameworks with a managed platform | LangChain LangSmith Agent Builder (on LangGraph / deepagents), CrewAI AMP |
| "Describe it and we build it" no-code builders | Relevance AI (Invent), Lindy |
| Self-hostable workflow builders with agent nodes | Dify, n8n |

## 2. Platform notes

### OpenAI — AgentKit Agent Builder and Workspace Agents
- **Agent Builder** (launched Oct 2025) is a visual canvas of nodes with templates, guardrail nodes (jailbreak and hallucination examples), preview runs, inline eval configuration, and version history `[S1]`.
- **It is being retired.** OpenAI's launch page, updated 2026-06-03, says Agent Builder and Evals are winding down and will no longer be available on the platform from **2026-11-30**; it points users to the Agents SDK (code) or Workspace Agents in ChatGPT `[S1]`. (The OpenAI page returned HTTP 403 to a direct fetch; this is taken from the search index's copy of the page — verify.)
- **Workspace Agents** (2026-04-22) are Codex-powered shared agents described as an evolution of GPTs. They run in the cloud, persist across tasks, run on schedules or triggers, connect to Slack, Google Drive, Microsoft apps, Salesforce and Notion, and can require approval for sensitive actions such as sending email. Enterprise admins get role-based controls, a Compliance API, and the ability to pause agents `[S2]` `[S3 (secondary)]`.
- **Relevance to us:** the retirement is the clearest available evidence that agents built inside a vendor's console are a lock-in risk. Customers who built there must now rebuild.

### Microsoft Copilot Studio
- Autonomous agents run in the background on triggers (e.g., watching a Dataverse table) and escalate to humans `[S4]`.
- Knowledge sources include SharePoint, OneDrive, Teams files, Dataverse and website content `[S5 (secondary)]`, plus custom Azure AI Search indexes `[S6]`.
- Human-in-the-loop: the **Request for Information** action in agent flows pauses for structured human input (text, numbers, dates, yes/no), beyond simple approvals; launched as preview `[S7]` `[S8]`.
- Conversational "describe your agent" creation, answer citations, and publishing to external channels via Azure Bot Service (which includes Telegram) **(TK)**.

### Google — Gemini Enterprise Agent Platform / Agent Designer
- Announced at Cloud Next '26 (2026-04-22) as the successor to Vertex AI: Agent Studio (low-code), a graph-based ADK, Agent Identity and Agent Gateway for governance, and 200+ models including Claude `[S9 (secondary)]`.
- Agent Designer / Workflow Builder: build from natural-language prompts or a visual editor; connect Google, third-party and custom data sources; schedule workflows; pause workflows for human sign-off. Tools are limited to what the admin has provisioned `[S10]`.
- Google Search grounding is a built-in tool, reported as on by default in Agent Designer `[S11 (secondary)]`. Agent Engine is the managed production runtime `[S12]`.

### Amazon Bedrock AgentCore
- Infrastructure for agents built in code with any framework **(TK)**, not a no-code builder.
- **Policy** (preview, 2025-12-02): intercepts every tool call through AgentCore Gateway; rules written in natural language compile to Cedar `[S13]`. Example: refunds up to $100 allowed, larger ones need a human `[S14 (secondary)]`.
- **Evaluations** (preview): 13 built-in evaluators plus custom model-based scorers, CloudWatch dashboard `[S13]`.
- **Episodic memory**: agents "learn and adapt from experiences" `[S13]`. Consumption pricing `[S13]`.

### LangChain — LangSmith Agent Builder
- GA 2026-01-13 on all LangSmith plans. Describe a goal in plain language; it writes instructions, picks tools, and adds subagents. Agents improve from feedback via memory, can "seek permission before executing sensitive tasks", connect tools through remote MCP, and support bring-your-own-model `[S15]`.
- Sharing is clone-within-workspace plus API invocation; no export of agent definitions is described `[S15]`. Feb 2026 added file uploads, a shared tool registry and a persistent Chat agent `[S16 (secondary)]`.
- Underlying LangGraph is open source and self-hostable **(TK)**. LangSmith is the reference tracing/eval product in this space **(TK)**.

### CrewAI AMP
- Positioned as an "Agent Management Platform" with memory, guardrails, flows, RBAC and audit logs `[S17]`; code and no-code authoring, deployable across infrastructure `[S18 (secondary)]`. A visual builder with an AI copilot and deployment to AWS/Azure/GCP is reported `[S19 (secondary)]`.
- The open-source CrewAI framework (role/goal/backstory agents) is self-hostable **(TK)**.

### Relevance AI — Invent
- Invent is "a forward-deployed agent" that, from a described process (inputs, systems, judgment calls, success measures), creates the Agents, Tools, Triggers and Workforces, staging changes as drafts for review `[S20]`.
- Builds an Evals suite from an agent's real usage, fixes failing checks with approval, restores earlier versions into draft `[S20]`. The page warns Invent "consumes significant credits" `[S20]`.
- Sept 2026 update reportedly extends Invent to Knowledge tables, Triggers and Evals `[S21 (secondary)]`.

### Lindy
- No-code: "describe what you need" and the platform builds the agent; multi-agent collaboration, voice agents, credit-metered pricing from ~$49.99/month; integration counts and plan names conflict across sources `[S22 (secondary)]` `[S23 (secondary)]`.

### Dify
- Visual workflow builder with a full RAG pipeline (hybrid BM25 + vector, reranking, metadata filters), agent nodes with iterative "agentic RAG", and a Human Input node that pauses workflows (added v1.13.0) `[S24 (secondary)]` `[S25]`.
- Self-hostable; its Helm chart supports pgvector `[S25]`. **License:** modified Apache 2.0 that bars unauthorized multi-tenant SaaS use `[S24 (secondary)]`.

### n8n
- AI Agent node with tool-level human review: execution pauses before a gated tool runs; approval channels include Slack, Teams, Discord, **Telegram**, Gmail and native chat `[S26 (secondary)]`. Reported as new in n8n 2.6 beta — verify.
- Self-hostable, fair-code license, and a native Telegram trigger **(TK)**.

---

## 3. Feature matrix

Legend: ✅ documented · ◐ partial or possible with assembly · — not found in sources reviewed · **TK** training knowledge, verify. Rows map to Agent Factory requirements in `CLAUDE.md`.

| Capability (our requirement) | OpenAI | Copilot Studio | Gemini Ent. | AgentCore | LangSmith AB | CrewAI AMP | Relevance AI | Lindy | Dify | n8n | **Agent Factory (target)** |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Build agent from a natural-language description | ✅ WA `[S2]` | ✅ TK | ✅ `[S10]` | — (code-first) | ✅ `[S15]` | ◐ copilot `[S19]` | ✅ `[S20]` | ✅ `[S22]` | — | — | ✅ from a **job description** |
| **Autonomously researches the public web to educate the agent before it starts** | — | — | — | — | — | — | — | — | — | — | ✅ core loop |
| Knowledge from user-supplied docs / connectors | ✅ TK | ✅ `[S5]` `[S6]` | ✅ `[S10]` | ◐ via code | ✅ uploads `[S16]` | ✅ `[S17]` | ✅ `[S21]` | ✅ TK | ✅ `[S25]` | ◐ via nodes | ✅ plus self-gathered |
| Coverage scoring per knowledge domain, with visible gaps | — | — | — | — | — | — | — | — | — | — | ✅ |
| Live web grounding at answer time | ✅ TK | ✅ TK | ✅ `[S11]` | ◐ via tools | ◐ via tools | ◐ via tools | ◐ via tools | ◐ TK | ◐ via tools | ◐ via tools | ✅ |
| **Claim-level verification of each answer before delivery** (supported / contradicted / unverifiable) | ◐ hallucination guardrail node `[S1]` (retiring) | — | — | ◐ offline evals `[S13]` | — | — | ◐ offline evals `[S20]` | — | — | — | ✅ per answer, shown in UI |
| Offline eval suite | ✅ (retiring) `[S1]` | ✅ TK | ✅ TK | ✅ `[S13]` | ✅ TK | ✅ TK | ✅ `[S20]` | — | ◐ TK | — | ✅ verifier eval in CI |
| Human approval of sensitive actions | ✅ `[S2]` | ✅ `[S7]` | ✅ `[S10]` | ✅ `[S14]` | ✅ `[S15]` | ✅ `[S19]` | ✅ `[S20]` | ✅ TK | ✅ `[S24]` | ✅ `[S26]` | ✅ |
| Named, graduated autonomy levels per agent (advisor → full) | ◐ | ◐ | ◐ | ◐ policy rules | ◐ | ◐ | ◐ | ◐ | — | — | ✅ 3 levels, editable |
| Policy on tool calls (allowlist, budgets) | ✅ TK | ✅ TK | ✅ admin-provisioned `[S10]` | ✅ Cedar `[S13]` | ◐ | ✅ guardrails `[S17]` | ◐ | ◐ | ◐ | ◐ | ✅ |
| Versioning with diff and rollback | ✅ `[S1]` (retiring) | ✅ TK | ◐ TK | — | ◐ TK | — | ✅ restore `[S20]` | — | ◐ TK | ✅ TK | ✅ persona + guardrails, side-by-side diff |
| Learns from feedback over time (memory) | ✅ TK | — | — | ✅ episodic `[S13]` | ✅ `[S15]` | ✅ `[S17]` | ✅ `[S20]` | — | — | ◐ | ✅ |
| **"Study this topic" / full-refresh on command, producing a new versioned persona** | — | — | — | — | — | — | — | — | — | — | ✅ UI + Telegram button |
| **Export persona + knowledge as a portable bundle for another LLM** | — | — | — | — (code is yours) | — `[S15]` | — | — | — | ◐ DSL export TK | ◐ workflow JSON TK | ✅ persona.md/json, digest, sources.csv, chunks.jsonl |
| Telegram as a command + approval channel | — | ◐ via Azure Bot TK | — | — | — | — | — | — | ◐ plugin TK | ✅ `[S26]` | ✅ native, inline buttons |
| Fully self-hostable, runs with zero paid APIs (local models) | — | — | — | — | ◐ LangGraph OSS TK | ◐ OSS framework TK | — | — | ✅ (license limits SaaS) `[S24]` | ✅ TK | ✅ Ollama + SearXNG |
| Same codebase local → cloud (Codespaces → AWS) | — | — | — | ◐ | ◐ | ✅ multi-cloud `[S19]` | — | — | ◐ | ◐ | ✅ |

**What the matrix says:** "Build an agent from a description", human approvals, evals and tool policies are now **table stakes** — every serious competitor has some form of them, so Agent Factory must match them, not market them. The empty rows are where it can win.

---

## 4. The five differentiators Agent Factory must win on

### D1 — Self-education from a job description, with cited coverage and visible gaps
Every "describe it" builder reviewed (LangSmith Agent Builder, Relevance Invent, Gemini Agent Designer, Lindy, Workspace Agents) turns a description into **configuration**: instructions, tools, subagents, triggers. The **knowledge** still comes from what the customer uploads or connects. None was found that goes out, researches the role across public sources, scores coverage per domain, and reports what it could not learn. A targeted search for exactly this product found none end-to-end `[S27 (secondary)]`.
**Must deliver:** `analyze_job → execute_research → evaluate_coverage` producing a domain coverage view the user can watch live, with research gaps as first-class objects, not failures. The "ready for duty" moment should show *what it learned and from where*.
**Proof point to build:** the Live Education View and a coverage percentage that is honest (gaps shown, not hidden).

### D2 — Verify before delivery, claim by claim, visible to the user
Competitors verify at the **fleet** level (offline evals: AgentCore's 13 evaluators, Relevance Evals, OpenAI's retiring Evals) or with a generic guardrail node. None reviewed documents a per-answer procedure that extracts claims, checks each against the agent's own sources and the live web, revises on contradiction, and shows the user which claims are supported, contradicted, or unverifiable.
**Must deliver:** the `verify` procedure in the Runtime graph, a verification badge plus sources on every answer, and the verifier eval harness in CI with published accuracy numbers. **Risk:** small local models verify poorly (see `BUILD_GUIDE.md`); the separate `VERIFIER_MODEL` setting is what keeps this claim honest.

### D3 — The agent belongs to the user: portable Persona + Education bundle
Agents built in these consoles live there. LangSmith shares by cloning within a workspace `[S15]`; OpenAI is retiring Agent Builder on 2026-11-30, forcing rebuilds `[S1]`. Dify and n8n export *workflow definitions* **(TK)**, which only run inside Dify or n8n.
**Must deliver:** the export zip from spec §2 (paste-ready `persona.md` for Claude Projects or any LLM, re-importable `persona.json`, `knowledge_digest.md`, `sources.csv`, `chunks.jsonl`) and a tested export → import round trip.
**Recommendation for M1 (owner decision):** also emit the agent as an **Agent Skills** folder (`SKILL.md` + references). Anthropic published the format as an open standard in Dec 2025, and it is reported as adopted by Claude, OpenAI Codex/ChatGPT, GitHub Copilot, Cursor and Gemini CLI `[S28 (secondary)]` `[S29 (secondary)]`. That makes "import into Claude or any other LLM" true at the tool level, not only as a pasted prompt. It is an addition to the spec's export list, so it is not adopted without approval.

### D4 — Study on command: directed learning, versioned, from your phone
Competitor "learning" is **passive memory**: the agent retains corrections or past episodes (LangSmith `[S15]`, AgentCore episodic memory `[S13]`, CrewAI `[S17]`). None reviewed lets the user tell a running agent "go study X" (or "refresh everything"), runs scoped research, publishes a new persona version with a diff, and resumes the agent on it. n8n is the only reviewed platform with Telegram approvals `[S26]`, and it is a workflow tool without the research loop.
**Must deliver:** the spec §4 Study flow (interrupt at a safe checkpoint → scoped Factory subgraph → new persona version → `Command(resume=...)`) with a summary of what was learned, plus sources, sent to both UI and Telegram. The interrupt-survives-restart test is what makes this credible.

### D5 — Own the whole stack: zero-API local run, same code to AWS
The hyperscaler builders (OpenAI, Microsoft, Google, AWS) are SaaS or managed-cloud only. The self-hostable options carry conditions: Dify's license bars unauthorized multi-tenant SaaS `[S24]`, and LangGraph/CrewAI self-hosting covers the framework, not a finished product **(TK)**. Agent Factory runs fully on Ollama + SearXNG at zero API cost, auto-detects Codespaces, and migrates to AWS with Terraform and OIDC, from one codebase.
**Must deliver:** the three deployment profiles behind provider protocols, `dev-up.sh` working on first run, and the migration runbook kept accurate. This is also the privacy story: research and personas never leave the user's machine in `local`.

---

## 5. Table stakes to match (not to market)

From the matrix, these are expected by buyers and present across competitors. Missing any of them would read as an immature product:

1. **MCP tool connectivity** — LangSmith, Workspace Agents and others connect tools via MCP or large connector catalogs `[S15]` `[S2]`. The spec's `ResearchTool` / tool-allowlist design should accept MCP servers as a tool source. *(Flag for M1.)*
2. **Policy on every tool call** with budgets — AgentCore Policy sets the bar `[S13]`.
3. **Tracing per run** — LangSmith-class observability **(TK)**; spec already requires OpenTelemetry and optional LangSmith.
4. **Versioning with rollback** — Relevance and OpenAI have it `[S20]` `[S1]`.
5. **Scheduled / triggered runs** — Workspace Agents, Gemini, Copilot Studio `[S2]` `[S10]` `[S4]`. The spec doesn't list scheduling explicitly. *(Flag for M1; a scheduled knowledge refresh is a natural fit.)*

## 6. Where we should not compete

- **Integration breadth** (Lindy, n8n, Microsoft, Google catalogs in the hundreds to thousands). Lean on MCP rather than building connectors.
- **Enterprise identity and governance** (Entra, Google Agent Identity/Gateway `[S9]`). Keep the multi-user-ready schema, but don't chase this before the core loop is excellent.
- **Voice agents** (Lindy `[S22]`). Out of scope.

## 7. Risks this analysis surfaces

| Risk | Mitigation in spec / recommendation |
|---|---|
| Research quality depends on SearXNG engines that rate-limit unpredictably | Coverage scoring makes thin research visible; Tavily/Firecrawl in `aws` profile |
| Local verifier models are weak, which would undercut D2 | Separate `VERIFIER_MODEL`; publish eval accuracy; flag unverifiable claims rather than hide them |
| YouTube transcripts blocked from cloud IPs | Already handled as a recorded research gap (spec §1) |
| Hyperscalers add "research the web to build knowledge" quickly | Ship D1 + D2 together; the combination (cited education *and* per-answer verification) is harder to copy than either alone |
| Copyright exposure from self-gathered knowledge | Spec already requires summaries/excerpts + citations, robots.txt, no paywalls |

---

## Sources

| ID | Source |
|---|---|
| S1 | [OpenAI — Introducing AgentKit](https://openai.com/index/introducing-agentkit/) (wind-down note dated 2026-06-03, read via search index; direct fetch returned 403) |
| S2 | [OpenAI — Introducing workspace agents in ChatGPT](https://openai.com/index/introducing-workspace-agents-in-chatgpt/) |
| S3 | [The Decoder — OpenAI launches Workspace Agents](https://the-decoder.com/openai-launches-workspace-agents-that-turn-chatgpt-from-a-chatbot-into-a-team-automation-platform/) (secondary) |
| S4 | [Microsoft Learn — Value of Copilot Studio to create agents](https://learn.microsoft.com/en-us/training/modules/describe-business-value-microsoft-power-platform/6-describe-value-copilot-studio-create-agents) |
| S5 | [Grazitti — Copilot Studio agents](https://www.grazitti.com/blog/build-customize-and-deploy-intelligent-agents-with-microsoft-copilot-studio/) (secondary) |
| S6 | [Microsoft Copilot blog — autonomous agents](https://www.microsoft.com/en-us/microsoft-copilot/blog/?p=3581) |
| S7 | [Microsoft Learn — Request information from human review in agent flows](https://learn.microsoft.com/en-us/microsoft-copilot-studio/flows-request-for-information) |
| S8 | [Microsoft Copilot blog — Introducing request for information](https://www.microsoft.com/en-us/microsoft-copilot/blog/copilot-studio/introducing-request-for-information-in-copilot-studio-agent-flows/) |
| S9 | [Pasquale Pillitteri — Gemini Enterprise Agent Platform (Next '26)](https://pasqualepillitteri.it/en/news/1311/gemini-enterprise-agent-platform-google-next-2026) (secondary) |
| S10 | [Google Cloud docs — Gemini Enterprise Agent Designer](https://docs.cloud.google.com/gemini/enterprise/docs/agent-designer) |
| S11 | [Uravation — Vertex AI Agent Builder guide 2026](https://uravation.com/media/vertex-ai-agent-builder-complete-guide-2026/) (secondary) |
| S12 | [Google Cloud — Vertex AI Agent Builder](https://cloud.google.com/vertex-ai-search-and-conversation) |
| S13 | [AWS What's New — AgentCore Policy, Evaluations (2025-12-02)](https://aws.amazon.com/about-aws/whats-new/2025/12/amazon-bedrock-agentcore-policy-evaluations-preview) |
| S14 | [TechCrunch — AWS announces new capabilities for its AI agent builder](https://techcrunch.com/2025/12/02/aws-announces-new-capabilities-for-its-ai-agent-builder/) (secondary) |
| S15 | [LangChain — LangSmith Agent Builder GA (2026-01-13)](https://www.langchain.com/blog/langsmith-agent-builder-generally-available) |
| S16 | [LangChain changelog](https://changelog.langchain.com/announcements/ann_juCqHssOp6ale) (Feb 2026 update as summarized by search; secondary) |
| S17 | [CrewAI blog — CrewAI AMP](https://blog.crewai.com/crewai-amp-the-agent-management-platform/) |
| S18 | [Verdantix — CrewAI AMP](https://atlas.verdantix.com/crewai/crewai-amp) (secondary) |
| S19 | [Daily Dose of DS — agentic AI terms (CrewAI AMP section)](https://blog.dailydoseofds.com/p/30-must-know-agentic-ai-terms) (secondary) |
| S20 | [Relevance AI docs — Invent](https://relevanceai.com/docs/build/invent/invent.md) |
| S21 | [Anavem — Relevance AI Invent, Sept 2026](https://www.anavem.com/news/relevance-ai-invent-2026-09) (secondary) |
| S22 | [Automation Atlas — Lindy pricing 2026](https://automationatlas.io/answers/lindy-pricing-explained-2026/) (secondary) |
| S23 | [Prospeo — Lindy review 2026](https://prospeo.io/s/lindy-pricing-reviews-pros-and-cons) (secondary) |
| S24 | [PromptQuorum — Dify review](https://www.promptquorum.com/power-local-llm/dify-ai-workflow-builder-review) (secondary) |
| S25 | [Alauda docs — Dify main features](https://docs.alauda.io/ai/2.1/dify/overview/features.html) |
| S26 | [GrowwStacks — n8n human approval loops](https://growwstacks.com/blog/n8n-human-approval-loops-for-ai-automations) (secondary) |
| S27 | Targeted web search, 2026-10-19: "AI agent builder automatically researches the web to train agent from job description" — closest results were [Emergent](https://emergent.sh/ai-agent-builder/knowledge-base), [Agent.ai knowledge agents](https://docs.agent.ai/knowledge-agents/quickstart), [Taskade](https://www.taskade.com/blog/how-to-train-ai-agents-with-your-knowledge); none end-to-end (secondary) |
| S28 | [Atlan — What are Agent Skills](https://atlan.com/know/ai-agent/ai-agent-skills/what-are-agent-skills/) (secondary) |
| S29 | [inference.sh — Agent Skills: the open standard](https://inference.sh/blog/skills-agent-skills-overview) (secondary) |
