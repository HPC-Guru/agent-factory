"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap } from "./client";
import type { AutonomyLevel, AvatarSpec, Guardrails, PersonaUpdate, Seed, SkillUpdate, SourceType } from "./types";

/** Every query key in one place so invalidation stays consistent. */
export const keys = {
  auth: ["auth"] as const,
  agents: ["agents"] as const,
  agent: (id: string) => ["agents", id] as const,
  research: (id: string) => ["agents", id, "research"] as const,
  runEvents: (id: string, runId: string) => ["agents", id, "events", runId] as const,
  persona: (id: string) => ["agents", id, "persona"] as const,
  personaVersions: (id: string) => ["agents", id, "persona", "versions"] as const,
  personaVersion: (id: string, v: number) => ["agents", id, "persona", "versions", v] as const,
  personaDiff: (id: string, from: number, to: number) => ["agents", id, "persona", "diff", from, to] as const,
  guardrails: (id: string) => ["agents", id, "guardrails"] as const,
  guardrailsVersions: (id: string) => ["agents", id, "guardrails", "versions"] as const,
  policy: ["policy"] as const,
  sources: (id: string, params: SourceParams) => ["agents", id, "sources", params] as const,
  knowledgeSearch: (id: string, q: string) => ["agents", id, "knowledge-search", q] as const,
  knowledgeStats: (id: string) => ["agents", id, "knowledge-stats"] as const,
  conversations: (id: string) => ["agents", id, "conversations"] as const,
  messages: (conversationId: string) => ["conversations", conversationId, "messages"] as const,
  taskRun: (taskRunId: string) => ["task-runs", taskRunId] as const,
  taskRuns: (id: string) => ["agents", id, "task-runs"] as const,
  approvals: (status: ApprovalFilter) => ["approvals", status] as const,
  audit: (agentId: string | null) => ["audit", agentId] as const,
  skillLibrary: (q: string) => ["skills", "library", q] as const,
  skills: (id: string) => ["agents", id, "skills"] as const,
  skill: (id: string, name: string) => ["agents", id, "skills", name] as const,
  skillVersion: (id: string, name: string, v: number) => ["agents", id, "skills", name, "versions", v] as const,
  settings: ["settings"] as const,
  credentials: ["settings", "credentials"] as const,
  telegramLinks: ["settings", "telegram-links"] as const,
};

export type ApprovalFilter = "pending" | "approved" | "rejected" | "expired" | "all";
export interface SourceParams {
  q?: string;
  domain?: string;
  source_type?: SourceType;
  limit: number;
  offset: number;
}

// ── Auth ────────────────────────────────────────────────────────────────────

export function useAuthState() {
  return useQuery({
    queryKey: keys.auth,
    queryFn: async () => unwrap(await api.GET("/api/auth/state")),
    staleTime: 60_000,
  });
}

export function useLogin() {
  const qc = useQueryClient();
  return useMutation({
    meta: { silent: true },
    mutationFn: async (body: { email: string; password: string }) =>
      unwrap(await api.POST("/api/auth/login", { body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.auth }),
  });
}

export function useSetupOwner() {
  const qc = useQueryClient();
  return useMutation({
    meta: { silent: true },
    mutationFn: async (body: { email: string; password: string; display_name: string }) =>
      unwrap(await api.POST("/api/auth/setup", { body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.auth }),
  });
}

export function useLogout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      await api.POST("/api/auth/logout");
    },
    onSuccess: () => qc.clear(),
  });
}

// ── Agents ──────────────────────────────────────────────────────────────────

export function useAgents() {
  return useQuery({
    queryKey: keys.agents,
    queryFn: async () => unwrap(await api.GET("/api/agents")),
  });
}

export function useAgent(agentId: string) {
  return useQuery({
    queryKey: keys.agent(agentId),
    queryFn: async () => unwrap(await api.GET("/api/agents/{agent_id}", { params: { path: { agent_id: agentId } } })),
  });
}

export interface CreateAgentInput {
  job_description: string;
  name?: string | null;
  autonomy_level: AutonomyLevel;
  source_types: SourceType[];
  avatar?: AvatarSpec | null;
  seed?: Seed | null;
}

export function useCreateAgent() {
  const qc = useQueryClient();
  return useMutation({
    meta: { silent: true },
    mutationFn: async (body: CreateAgentInput) => unwrap(await api.POST("/api/agents", { body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.agents }),
  });
}

export function useDeleteAgent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (agentId: string) => {
      await api.DELETE("/api/agents/{agent_id}", { params: { path: { agent_id: agentId } } });
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.agents }),
  });
}

export function usePauseResume(agentId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (pause: boolean) => {
      const params = { params: { path: { agent_id: agentId } } };
      return unwrap(
        pause
          ? await api.POST("/api/agents/{agent_id}/pause", params)
          : await api.POST("/api/agents/{agent_id}/resume", params),
      );
    },
    onSuccess: (agent) => {
      qc.setQueryData(keys.agent(agentId), agent);
      void qc.invalidateQueries({ queryKey: keys.agents });
    },
  });
}

export function useStudy(agentId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (topic: string | null) => {
      await api.POST("/api/agents/{agent_id}/study", {
        params: { path: { agent_id: agentId } },
        body: { topic },
      });
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: keys.agent(agentId) });
      void qc.invalidateQueries({ queryKey: keys.research(agentId) });
    },
  });
}

export function useResearchRuns(agentId: string) {
  return useQuery({
    queryKey: keys.research(agentId),
    queryFn: async () =>
      unwrap(await api.GET("/api/agents/{agent_id}/research", { params: { path: { agent_id: agentId } } })),
  });
}

export function useRunEvents(agentId: string, runId: string | null) {
  return useQuery({
    queryKey: keys.runEvents(agentId, runId ?? "none"),
    enabled: Boolean(runId),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/agents/{agent_id}/events/history", {
          params: { path: { agent_id: agentId }, query: { run_id: runId, limit: 2000 } },
        }),
      ),
    staleTime: Infinity,
  });
}

export function useImportAgent() {
  const qc = useQueryClient();
  return useMutation({
    meta: { silent: true },
    mutationFn: async (files: { bundle?: File; persona?: File; chunks?: File }) => {
      const form = new FormData();
      if (files.bundle) form.append("bundle", files.bundle);
      if (files.persona) form.append("persona_json", files.persona);
      if (files.chunks) form.append("chunks_jsonl", files.chunks);
      return unwrap(
        await api.POST("/api/agents/import", {
          body: {} as never,
          bodySerializer: () => form,
        }),
      );
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.agents }),
  });
}

// ── Persona ─────────────────────────────────────────────────────────────────

export function usePersona(agentId: string) {
  return useQuery({
    queryKey: keys.persona(agentId),
    queryFn: async () =>
      unwrap(await api.GET("/api/agents/{agent_id}/persona", { params: { path: { agent_id: agentId } } })),
  });
}

export function usePersonaVersions(agentId: string) {
  return useQuery({
    queryKey: keys.personaVersions(agentId),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/agents/{agent_id}/persona/versions", {
          params: { path: { agent_id: agentId } },
        }),
      ),
  });
}

export function usePersonaDiff(agentId: string, from: number | null, to: number | null) {
  return useQuery({
    queryKey: keys.personaDiff(agentId, from ?? 0, to ?? 0),
    enabled: from !== null && to !== null && from !== to,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/agents/{agent_id}/persona/diff", {
          params: { path: { agent_id: agentId }, query: { from: from ?? 0, to: to ?? 0 } },
        }),
      ),
    placeholderData: keepPreviousData,
  });
}

function invalidatePersona(qc: ReturnType<typeof useQueryClient>, agentId: string) {
  void qc.invalidateQueries({ queryKey: keys.persona(agentId) });
  void qc.invalidateQueries({ queryKey: keys.agent(agentId) });
  void qc.invalidateQueries({ queryKey: keys.agents });
}

export function useUpdatePersona(agentId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: PersonaUpdate) =>
      unwrap(await api.PUT("/api/agents/{agent_id}/persona", { params: { path: { agent_id: agentId } }, body })),
    onSuccess: () => invalidatePersona(qc, agentId),
  });
}

export function useRollbackPersona(agentId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (version: number) =>
      unwrap(
        await api.POST("/api/agents/{agent_id}/persona/rollback", {
          params: { path: { agent_id: agentId } },
          body: { version },
        }),
      ),
    onSuccess: () => invalidatePersona(qc, agentId),
  });
}

// ── Guardrails ──────────────────────────────────────────────────────────────

export function useGuardrails(agentId: string) {
  return useQuery({
    queryKey: keys.guardrails(agentId),
    queryFn: async () =>
      unwrap(await api.GET("/api/agents/{agent_id}/guardrails", { params: { path: { agent_id: agentId } } })),
  });
}

export function useGuardrailsVersions(agentId: string) {
  return useQuery({
    queryKey: keys.guardrailsVersions(agentId),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/agents/{agent_id}/guardrails/versions", {
          params: { path: { agent_id: agentId } },
        }),
      ),
  });
}

function invalidateGuardrails(qc: ReturnType<typeof useQueryClient>, agentId: string) {
  void qc.invalidateQueries({ queryKey: keys.guardrails(agentId) });
  void qc.invalidateQueries({ queryKey: keys.agent(agentId) });
  void qc.invalidateQueries({ queryKey: keys.agents });
}

export function useUpdateGuardrails(agentId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: { guardrails: Guardrails; change_note: string }) =>
      unwrap(
        await api.PUT("/api/agents/{agent_id}/guardrails", {
          params: { path: { agent_id: agentId } },
          body,
        }),
      ),
    onSuccess: () => invalidateGuardrails(qc, agentId),
  });
}

export function useRollbackGuardrails(agentId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (version: number) =>
      unwrap(
        await api.POST("/api/agents/{agent_id}/guardrails/rollback", {
          params: { path: { agent_id: agentId } },
          body: { version },
        }),
      ),
    onSuccess: () => invalidateGuardrails(qc, agentId),
  });
}

export function usePolicy() {
  return useQuery({
    queryKey: keys.policy,
    queryFn: async () => unwrap(await api.GET("/api/policy")),
    staleTime: Infinity,
  });
}

// ── Knowledge ───────────────────────────────────────────────────────────────

export function useSources(agentId: string, params: SourceParams) {
  return useQuery({
    queryKey: keys.sources(agentId, params),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/agents/{agent_id}/knowledge/sources", {
          params: {
            path: { agent_id: agentId },
            query: {
              q: params.q || null,
              domain: params.domain || null,
              source_type: params.source_type ?? null,
              limit: params.limit,
              offset: params.offset,
            },
          },
        }),
      ),
    placeholderData: keepPreviousData,
  });
}

export function useKnowledgeSearch(agentId: string, q: string) {
  return useQuery({
    queryKey: keys.knowledgeSearch(agentId, q),
    enabled: q.trim().length >= 2,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/agents/{agent_id}/knowledge/search", {
          params: { path: { agent_id: agentId }, query: { q, k: 8 } },
        }),
      ),
    placeholderData: keepPreviousData,
  });
}

export function useKnowledgeStats(agentId: string) {
  return useQuery({
    queryKey: keys.knowledgeStats(agentId),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/agents/{agent_id}/knowledge/stats", {
          params: { path: { agent_id: agentId } },
        }),
      ),
  });
}

export function useDeleteSource(agentId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (sourceId: string) => {
      await api.DELETE("/api/agents/{agent_id}/knowledge/sources/{source_id}", {
        params: { path: { agent_id: agentId, source_id: sourceId } },
      });
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["agents", agentId, "sources"] });
      void qc.invalidateQueries({ queryKey: keys.knowledgeStats(agentId) });
      void qc.invalidateQueries({ queryKey: keys.agent(agentId) });
    },
  });
}

// ── Conversations & tasks ───────────────────────────────────────────────────

export function useConversations(agentId: string) {
  return useQuery({
    queryKey: keys.conversations(agentId),
    queryFn: async () =>
      unwrap(await api.GET("/api/agents/{agent_id}/conversations", { params: { path: { agent_id: agentId } } })),
  });
}

/** Task statuses that mean work is still in flight (backend RunStatus). */
export const ACTIVE_TASK_STATUSES = new Set(["queued", "running", "interrupted", "awaiting_approval"]);
const FALLBACK_POLL_MS = 5_000;

export function useMessages(conversationId: string | null) {
  return useQuery({
    queryKey: keys.messages(conversationId ?? "none"),
    enabled: Boolean(conversationId),
    // Live events drive updates; polling only covers a dropped stream while work is in flight.
    refetchInterval: (query) =>
      query.state.data?.some((m) => m.role === "user" && m.task_status && ACTIVE_TASK_STATUSES.has(m.task_status))
        ? FALLBACK_POLL_MS
        : false,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/conversations/{conversation_id}/messages", {
          params: { path: { conversation_id: conversationId ?? "" } },
        }),
      ),
  });
}

export function useSendMessage(agentId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: { content: string; conversation_id?: string | null }) =>
      unwrap(await api.POST("/api/agents/{agent_id}/messages", { params: { path: { agent_id: agentId } }, body })),
    onSuccess: (result) => {
      void qc.invalidateQueries({ queryKey: keys.messages(result.conversation_id) });
      void qc.invalidateQueries({ queryKey: keys.conversations(agentId) });
    },
  });
}

export function useTaskRun(taskRunId: string | null) {
  return useQuery({
    queryKey: keys.taskRun(taskRunId ?? "none"),
    enabled: Boolean(taskRunId),
    refetchInterval: (query) =>
      query.state.data && ACTIVE_TASK_STATUSES.has(query.state.data.status) ? FALLBACK_POLL_MS : false,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/task-runs/{task_run_id}", {
          params: { path: { task_run_id: taskRunId ?? "" } },
        }),
      ),
  });
}

export function useTaskRuns(agentId: string) {
  return useQuery({
    queryKey: keys.taskRuns(agentId),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/agents/{agent_id}/task-runs", {
          params: { path: { agent_id: agentId }, query: { limit: 30 } },
        }),
      ),
  });
}

// ── Approvals & audit ───────────────────────────────────────────────────────

export function useApprovals(status: ApprovalFilter = "pending") {
  return useQuery({
    queryKey: keys.approvals(status),
    queryFn: async () => unwrap(await api.GET("/api/approvals", { params: { query: { status, limit: 100 } } })),
  });
}

export function useDecideApproval() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input: { id: string; approve: boolean; note?: string }) =>
      unwrap(
        await api.POST("/api/approvals/{approval_id}/decision", {
          params: { path: { approval_id: input.id } },
          body: { approve: input.approve, note: input.note ?? "" },
        }),
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["approvals"] });
      void qc.invalidateQueries({ queryKey: keys.agents });
    },
  });
}

export function useAudit(agentId: string | null) {
  return useQuery({
    queryKey: keys.audit(agentId),
    queryFn: async () => unwrap(await api.GET("/api/audit", { params: { query: { agent_id: agentId, limit: 100 } } })),
  });
}

// ── Skills ──────────────────────────────────────────────────────────────────

/** Download URLs: plain same-origin GETs, so the browser handles the zip and the auth cookie. */
export const skillDownloads = {
  library: "/api/skills/download",
  agent: (agentId: string) => `/api/agents/${agentId}/skills/download`,
  skill: (agentId: string, name: string) => `/api/agents/${agentId}/skills/${encodeURIComponent(name)}/download`,
};

export function useSkillLibrary(q: string) {
  return useQuery({
    queryKey: keys.skillLibrary(q),
    queryFn: async () => unwrap(await api.GET("/api/skills", { params: { query: { q: q || null } } })),
    placeholderData: keepPreviousData,
  });
}

export function useAgentSkills(agentId: string) {
  return useQuery({
    queryKey: keys.skills(agentId),
    queryFn: async () =>
      unwrap(await api.GET("/api/agents/{agent_id}/skills", { params: { path: { agent_id: agentId } } })),
  });
}

export function useSkill(agentId: string, name: string) {
  return useQuery({
    queryKey: keys.skill(agentId, name),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/agents/{agent_id}/skills/{name}", {
          params: { path: { agent_id: agentId, name } },
        }),
      ),
  });
}

export function useSkillVersion(agentId: string, name: string, version: number | null) {
  return useQuery({
    queryKey: keys.skillVersion(agentId, name, version ?? 0),
    enabled: version !== null,
    staleTime: Infinity,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/agents/{agent_id}/skills/{name}/versions/{version}", {
          params: { path: { agent_id: agentId, name, version: version ?? 0 } },
        }),
      ),
  });
}

function invalidateSkills(qc: ReturnType<typeof useQueryClient>, agentId: string) {
  void qc.invalidateQueries({ queryKey: keys.skills(agentId) });
  void qc.invalidateQueries({ queryKey: ["skills"] });
}

export function useGenerateSkills(agentId: string) {
  return useMutation({
    mutationFn: async () =>
      unwrap(await api.POST("/api/agents/{agent_id}/skills/generate", { params: { path: { agent_id: agentId } } })),
  });
}

export function useUpdateSkill(agentId: string, name: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: SkillUpdate) =>
      unwrap(
        await api.PUT("/api/agents/{agent_id}/skills/{name}", {
          params: { path: { agent_id: agentId, name } },
          body,
        }),
      ),
    onSuccess: (detail) => {
      qc.setQueryData(keys.skill(agentId, name), detail);
      invalidateSkills(qc, agentId);
    },
  });
}

export function useRollbackSkill(agentId: string, name: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (version: number) =>
      unwrap(
        await api.POST("/api/agents/{agent_id}/skills/{name}/rollback", {
          params: { path: { agent_id: agentId, name } },
          body: { version },
        }),
      ),
    onSuccess: (detail) => {
      qc.setQueryData(keys.skill(agentId, name), detail);
      invalidateSkills(qc, agentId);
    },
  });
}

export function useRetireSkill(agentId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (name: string) => {
      await api.DELETE("/api/agents/{agent_id}/skills/{name}", { params: { path: { agent_id: agentId, name } } });
    },
    onSuccess: () => invalidateSkills(qc, agentId),
  });
}

export function usePreviewImport() {
  return useMutation({
    meta: { silent: true },
    mutationFn: async (files: { persona: File | null; skills: File[] }) => {
      const form = new FormData();
      if (files.persona) form.append("persona", files.persona);
      for (const file of files.skills) form.append("skills", file);
      return unwrap(
        await api.POST("/api/skills/import/preview", {
          body: {} as never,
          bodySerializer: () => form,
        }),
      );
    },
  });
}

// ── Settings ────────────────────────────────────────────────────────────────

export function useSettingsInfo() {
  return useQuery({
    queryKey: keys.settings,
    queryFn: async () => unwrap(await api.GET("/api/settings")),
    refetchInterval: 30_000,
  });
}

export function useCredentials() {
  return useQuery({
    queryKey: keys.credentials,
    queryFn: async () => unwrap(await api.GET("/api/settings/credentials")),
  });
}

export function useSetCredential() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input: { name: string; value: string }) =>
      unwrap(
        await api.PUT("/api/settings/credentials/{name}", {
          params: { path: { name: input.name } },
          body: { value: input.value },
        }),
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: keys.credentials });
      void qc.invalidateQueries({ queryKey: keys.settings });
    },
  });
}

export function useDeleteCredential() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (name: string) => {
      await api.DELETE("/api/settings/credentials/{name}", { params: { path: { name } } });
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: keys.credentials });
      void qc.invalidateQueries({ queryKey: keys.settings });
    },
  });
}

export function useCreateLinkCode() {
  return useMutation({
    mutationFn: async () => unwrap(await api.POST("/api/settings/telegram/link-code")),
  });
}

export function useTelegramLinks() {
  return useQuery({
    queryKey: keys.telegramLinks,
    queryFn: async () => unwrap(await api.GET("/api/settings/telegram/links")),
  });
}

export function useDeleteTelegramLink() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (linkId: string) => {
      await api.DELETE("/api/settings/telegram/links/{link_id}", { params: { path: { link_id: linkId } } });
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: keys.telegramLinks });
      void qc.invalidateQueries({ queryKey: keys.settings });
    },
  });
}
