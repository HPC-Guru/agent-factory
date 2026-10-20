/** Event types published by the backend (backend/src/agent_factory/schemas/events.py). */
export const EVENT_TYPES = [
  "research.started",
  "research.plan",
  "research.source",
  "research.gap",
  "research.skipped",
  "research.coverage",
  "research.knowledge_built",
  "research.failed",
  "persona.synthesized",
  "persona.validated",
  "persona.updated",
  "guardrails.updated",
  "agent.ready",
  "agent.status",
  "study.completed",
  "skills.started",
  "skills.generated",
  "skills.failed",
  "task.started",
  "task.step",
  "task.verification",
  "task.approval_required",
  "task.completed",
  "task.failed",
  "budget.exceeded",
] as const;

export type EventType = (typeof EVENT_TYPES)[number];

export interface StreamEvent {
  id: number;
  type: EventType;
  agent_id: string | null;
  run_id: string | null;
  payload: Record<string, unknown>;
  created_at: string;
}
