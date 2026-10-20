# Agent Factory web console

Next.js 16 (App Router) · TypeScript · Tailwind 4 · shadcn/ui · Motion · TanStack Query.
Design language and tokens: [`../docs/DESIGN_SYSTEM.md`](../docs/DESIGN_SYSTEM.md).

```bash
npm ci
API_INTERNAL_URL=http://127.0.0.1:8000 npm run dev     # http://localhost:3000, API running separately
```

- The browser only talks to this origin. `src/app/api/[...path]/route.ts` proxies `/api/*` to
  `API_INTERNAL_URL` (read per request), so session cookies stay first-party and SSE streams through.
- The API client is generated from the backend's OpenAPI document: after changing API models,
  run `uv run agent-factory openapi -o ../frontend/openapi.json` in `backend/`, then `npm run gen:api`.
- Live updates come from Server-Sent Events (`src/hooks/use-event-stream.ts`); research timelines
  are folded from events by the pure `src/lib/education.ts`.

| Script                                        | Does                                                                                                                  |
| --------------------------------------------- | --------------------------------------------------------------------------------------------------------------------- |
| `npm run lint` / `typecheck` / `format:check` | ESLint, `tsc`, Prettier                                                                                               |
| `npm test`                                    | Vitest unit tests (`src/**/*.test.ts`)                                                                                |
| `npm run test:e2e`                            | Playwright against a running stack (`E2E_BASE_URL`, default `http://localhost:3000`); see `../docker-compose.e2e.yml` |
| `npm run build`                               | Standalone production build (used by the Dockerfile)                                                                  |
