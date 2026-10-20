/**
 * Folds the event stream of one research run into the view model the Education screen renders.
 * Pure and order-independent within a run (events are sorted by id first), so history replay
 * and live streaming produce the same state.
 */
import type { DomainCoverage, SourceType } from "@/lib/api/types";
import type { EventType, StreamEvent } from "@/lib/events";

export type Phase = "planning" | "researching" | "building" | "persona" | "validating" | "done" | "failed";

export const PHASES: { key: Exclude<Phase, "failed">; label: string; description: string }[] = [
  { key: "planning", label: "Plan", description: "Reading the brief, mapping knowledge domains" },
  { key: "researching", label: "Research", description: "Searching and reading public sources" },
  { key: "building", label: "Knowledge base", description: "Cleaning, chunking, de-duplicating" },
  { key: "persona", label: "Persona", description: "Writing the persona from cited evidence" },
  { key: "validating", label: "Validation", description: "Tracing every claim to a stored source" },
  { key: "done", label: "Ready", description: "Published as a new persona version" },
];

export interface PlanDomain {
  key: string;
  name: string;
  priority: number;
  queries: string[];
}

export interface FoundSource {
  id: number;
  url: string;
  title: string;
  sourceType: SourceType;
  domain: string;
  summary: string;
  iteration: number;
  at: string;
}

export interface Gap {
  id: number;
  domain: string;
  description: string;
  reason: string;
  sourceType: string | null;
}

export interface Skip {
  id: number;
  url: string;
  reason: string;
  detail: string;
  domain: string;
}

export interface TimelineItem {
  id: number;
  type: EventType;
  at: string;
  payload: Record<string, unknown>;
}

export interface EducationState {
  phase: Phase;
  kind: "initial" | "study" | "refresh" | null;
  roleTitle: string | null;
  domains: PlanDomain[];
  competitors: string[];
  sources: FoundSource[];
  gaps: Gap[];
  skipped: Skip[];
  coverage: Record<string, DomainCoverage>;
  iteration: number;
  followUps: string[];
  knowledge: { stored: number; added: number; chunks: number; duplicates: number } | null;
  persona: { claims: number; newClaims: number; changed: boolean } | null;
  validation: { checked: number; kept: number; removed: number } | null;
  ready: { message: string; personaVersion: number | null; sources: number; claims: number; gaps: number } | null;
  failure: string | null;
  timeline: TimelineItem[];
  lastEventId: number;
}

/** A fresh, empty state. A factory, not a constant: deriveEducation appends to these arrays. */
export function emptyEducation(): EducationState {
  return {
    phase: "planning",
    kind: null,
    roleTitle: null,
    domains: [],
    competitors: [],
    sources: [],
    gaps: [],
    skipped: [],
    coverage: {},
    iteration: 1,
    followUps: [],
    knowledge: null,
    persona: null,
    validation: null,
    ready: null,
    failure: null,
    timeline: [],
    lastEventId: 0,
  };
}

const str = (v: unknown, fallback = ""): string => (typeof v === "string" ? v : fallback);
const num = (v: unknown, fallback = 0): number => (typeof v === "number" && Number.isFinite(v) ? v : fallback);
const arr = <T>(v: unknown): T[] => (Array.isArray(v) ? (v as T[]) : []);

/** Events that read as milestones in the timeline (sources/skips render in their own lists). */
const MILESTONES: ReadonlySet<EventType> = new Set<EventType>([
  "research.started",
  "research.plan",
  "research.coverage",
  "research.knowledge_built",
  "research.failed",
  "persona.synthesized",
  "persona.validated",
  "agent.ready",
  "study.completed",
]);

export function deriveEducation(events: StreamEvent[]): EducationState {
  // History refetches can overlap with streamed events; each event id counts once.
  const unique = new Map<number, StreamEvent>();
  for (const event of events) unique.set(event.id, event);
  const sorted = [...unique.values()].sort((a, b) => a.id - b.id);
  const state = emptyEducation();
  const seenUrls = new Set<string>();

  for (const event of sorted) {
    const p = event.payload ?? {};
    state.lastEventId = Math.max(state.lastEventId, event.id);
    if (MILESTONES.has(event.type))
      state.timeline.push({ id: event.id, type: event.type, at: event.created_at, payload: p });

    switch (event.type) {
      case "research.started": {
        const kind = str(p.kind);
        state.kind = kind === "study" || kind === "refresh" ? kind : "initial";
        break;
      }
      case "research.plan":
        state.roleTitle = str(p.role_title) || null;
        state.domains = arr<Record<string, unknown>>(p.domains).map((d) => ({
          key: str(d.key),
          name: str(d.name, str(d.key)),
          priority: num(d.priority, 3),
          queries: arr<string>(d.queries),
        }));
        state.competitors = arr<string>(p.competitors);
        state.phase = "researching";
        break;
      case "research.source": {
        const url = str(p.url);
        if (seenUrls.has(url)) break;
        seenUrls.add(url);
        state.sources.push({
          id: event.id,
          url,
          title: str(p.title, url),
          sourceType: (str(p.source_type, "web") as SourceType) ?? "web",
          domain: str(p.domain),
          summary: str(p.summary),
          iteration: num(p.iteration, 1),
          at: event.created_at,
        });
        state.iteration = Math.max(state.iteration, num(p.iteration, 1));
        if (state.phase === "planning") state.phase = "researching";
        break;
      }
      case "research.gap":
        state.gaps.push({
          id: event.id,
          domain: str(p.domain),
          description: str(p.description),
          reason: str(p.reason),
          sourceType: typeof p.source_type === "string" ? p.source_type : null,
        });
        break;
      case "research.skipped":
        state.skipped.push({
          id: event.id,
          url: str(p.url),
          reason: str(p.reason),
          detail: str(p.detail),
          domain: str(p.domain),
        });
        break;
      case "research.coverage":
        state.iteration = Math.max(state.iteration, num(p.iteration, 1));
        for (const c of arr<DomainCoverage>(p.domains)) {
          if (c && typeof c.domain_key === "string") state.coverage[c.domain_key] = c;
        }
        state.followUps = arr<string>(p.follow_up_queries);
        break;
      case "research.knowledge_built":
        state.knowledge = {
          stored: num(p.sources_stored),
          added: num(p.new_sources),
          chunks: num(p.chunks_added),
          duplicates: num(p.duplicates_merged),
        };
        state.phase = "persona";
        break;
      case "persona.synthesized":
        state.persona = { claims: num(p.claims), newClaims: num(p.new_claims), changed: p.changed !== false };
        state.phase = "validating";
        break;
      case "persona.validated":
        state.validation = { checked: num(p.checked), kept: num(p.kept), removed: num(p.removed) };
        state.phase = "validating";
        break;
      case "agent.ready":
        state.ready = {
          message: str(p.message, "Ready for duty."),
          personaVersion: typeof p.persona_version === "number" ? p.persona_version : null,
          sources: num(p.sources),
          claims: num(p.claims),
          gaps: num(p.gaps),
        };
        for (const c of arr<DomainCoverage>(p.coverage)) {
          if (c && typeof c.domain_key === "string") state.coverage[c.domain_key] = c;
        }
        state.phase = "done";
        break;
      case "study.completed": {
        const learning = (p.learning ?? {}) as Record<string, unknown>;
        state.ready = {
          message: str(p.message, "Study session complete."),
          personaVersion: typeof learning.persona_version === "number" ? learning.persona_version : null,
          sources: num(learning.new_sources),
          claims: arr(learning.new_claims).length,
          gaps: arr(learning.gaps).length,
        };
        state.phase = "done";
        break;
      }
      case "research.failed":
        state.failure = str(p.error, str(p.message, "Research failed."));
        state.phase = "failed";
        break;
      default:
        break;
    }
  }

  // Building phase: research has ended (no more follow-ups) but the knowledge base isn't written yet.
  if (state.phase === "researching" && Object.keys(state.coverage).length > 0 && state.followUps.length === 0) {
    state.phase = "building";
  }
  return state;
}

export function phaseIndex(phase: Phase): number {
  return phase === "failed" ? -1 : PHASES.findIndex((p) => p.key === phase);
}

/** Domains in plan order, joined with their latest coverage score. */
export function coverageRows(
  state: EducationState,
): (PlanDomain & { coverage: DomainCoverage | null; found: number })[] {
  const plan =
    state.domains.length > 0
      ? state.domains
      : Object.values(state.coverage).map((c) => ({ key: c.domain_key, name: c.name, priority: 3, queries: [] }));
  return plan.map((d) => ({
    ...d,
    coverage: state.coverage[d.key] ?? null,
    found: state.sources.filter((s) => s.domain === d.key).length,
  }));
}
