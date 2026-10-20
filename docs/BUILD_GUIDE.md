# Build Guide — driving the milestones

The product is built from [`CLAUDE.md`](../CLAUDE.md) in milestones. Use **Claude Code** (it can run the stack and tests); a plain chat can't execute code, so it will produce files that have never run.

## Session loop (every milestone)

1. Start a session in the repo: *"Read CLAUDE.md and docs/MILESTONE_LOG.md, then do M<n>."*
2. Let it build, run, and fix until tests pass.
3. **Review before saying "continue"** (checklist below).
4. Commit: `git add -A && git commit -m "feat: M<n> <summary>"`.
5. Start the next milestone in a fresh session if the current one is long. `CLAUDE.md` and the milestone log carry the context.

## Review checklist

- [ ] It reports **actual command output** (compose up, test run), not "this should work".
- [ ] `docs/MILESTONE_LOG.md` has a new dated entry with known gaps.
- [ ] `docs/DECISIONS.md` lists any assumptions it made.
- [ ] `grep -rnE "TODO|NotImplementedError|^\s*pass$" backend frontend/src` returns nothing outside abstract interfaces.
- [ ] `.env.example` includes any new config keys.
- [ ] From M2.5 on: the walking-skeleton E2E test still passes.

## Milestone notes

| Milestone | What to watch for |
|---|---|
| M0 | Sources are cited, or each point is labeled "from training knowledge — verify". |
| M1 | Schemas are concrete Pydantic/SQL, not prose. Mermaid diagrams render. |
| M2 | `pre-commit autoupdate` run; Dependabot `uv` block uncommented; `docker compose --profile local --profile app up` starts `api` and `worker`. |
| M2.5 | You can click through job description → ready for duty → one chat reply → persona.md download. |
| M3 | YouTube/PDF failures become recorded research gaps, not crashes. |
| M4 | The verifier eval reports accuracy numbers. Check them before trusting a local verifier model. |
| M5 | Telegram: send `/study <topic>` from a linked chat; a non-linked chat is rejected. |
| M6 | Largest milestone; expect several sessions. Review in both themes and at phone width. |
| M7 | Dry-run `terraform plan` before any `apply`. |

## Known constraints

- **CPU-only machines and Codespaces** run local models slowly. Use the small model, `LLM_PROVIDER=openai_compatible` with your own free-tier key (Groq, Gemini, Mistral, OpenRouter), or `LLM_PROVIDER=anthropic`.
- **YouTube transcripts** are frequently blocked from cloud/datacenter IPs; expect them to work locally and fail on AWS.
- **SearXNG engines** rate-limit unpredictably; check `http://127.0.0.1:8080/stats` when research comes back thin.
- **Small local models** verify claims poorly. Route `VERIFIER_MODEL` to a stronger model if the eval shows it.
