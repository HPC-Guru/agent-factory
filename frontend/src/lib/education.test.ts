import { describe, expect, it } from "vitest";

import { coverageRows, deriveEducation } from "@/lib/education";
import type { StreamEvent } from "@/lib/events";

let nextId = 0;
function ev(type: StreamEvent["type"], payload: Record<string, unknown> = {}, id?: number): StreamEvent {
  nextId = id ?? nextId + 1;
  return { id: nextId, type, agent_id: "a", run_id: "r", payload, created_at: "2026-10-19T12:00:00Z" };
}

const plan = ev("research.plan", {
  role_title: "Bookkeeper",
  domains: [
    { key: "rec", name: "Reconciliation", priority: 1, queries: ["q"] },
    { key: "std", name: "Standards", priority: 2, queries: [] },
  ],
  competitors: ["Big firm"],
});

describe("deriveEducation", () => {
  it("walks the phases of an initial education run", () => {
    const events = [
      ev("research.started", { kind: "initial" }, 1),
      { ...plan, id: 2 },
      ev(
        "research.source",
        { url: "https://a.test/1", title: "A", domain: "rec", source_type: "web", iteration: 1 },
        3,
      ),
      ev("research.gap", { domain: "std", description: "No PDF", reason: "no_results" }, 4),
      ev(
        "research.coverage",
        {
          iteration: 1,
          domains: [
            {
              domain_key: "rec",
              name: "Reconciliation",
              score: 0.9,
              iteration: 1,
              source_count: 1,
              missing_topics: [],
            },
          ],
          follow_up_queries: [],
        },
        5,
      ),
      ev("research.knowledge_built", { sources_stored: 1, new_sources: 1, chunks_added: 3, duplicates_merged: 0 }, 6),
      ev("persona.synthesized", { changed: true, claims: 4 }, 7),
      ev("persona.validated", { checked: 4, kept: 3, removed: 1 }, 8),
      ev(
        "agent.ready",
        { message: "Agent A is ready for duty.", persona_version: 1, sources: 1, claims: 3, gaps: 1 },
        9,
      ),
    ];
    const state = deriveEducation(events);
    expect(state.phase).toBe("done");
    expect(state.kind).toBe("initial");
    expect(state.roleTitle).toBe("Bookkeeper");
    expect(state.sources).toHaveLength(1);
    expect(state.gaps).toHaveLength(1);
    expect(state.knowledge).toEqual({ stored: 1, added: 1, chunks: 3, duplicates: 0 });
    expect(state.validation).toEqual({ checked: 4, kept: 3, removed: 1 });
    expect(state.ready?.personaVersion).toBe(1);
    expect(state.lastEventId).toBe(9);
  });

  it("is order-independent and counts each event id once", () => {
    const source = ev("research.source", { url: "https://a.test/x", domain: "rec" }, 20);
    const a = deriveEducation([source, { ...plan, id: 19 }, source]);
    const b = deriveEducation([{ ...plan, id: 19 }, source]);
    expect(a.sources).toHaveLength(1);
    expect(a).toEqual(b);
  });

  it("never leaks state between calls", () => {
    deriveEducation([ev("research.source", { url: "https://a.test/leak", domain: "rec" }, 30)]);
    const fresh = deriveEducation([]);
    expect(fresh.sources).toEqual([]);
    expect(fresh.gaps).toEqual([]);
    expect(fresh.timeline).toEqual([]);
  });

  it("de-duplicates sources by URL and records failures", () => {
    const state = deriveEducation([
      ev("research.source", { url: "https://a.test/same", domain: "rec" }, 40),
      ev("research.source", { url: "https://a.test/same", domain: "rec" }, 41),
      ev("research.failed", { error: "Budget exceeded" }, 42),
    ]);
    expect(state.sources).toHaveLength(1);
    expect(state.phase).toBe("failed");
    expect(state.failure).toBe("Budget exceeded");
  });

  it("joins plan domains with coverage in plan order", () => {
    const state = deriveEducation([
      { ...plan, id: 50 },
      ev(
        "research.coverage",
        {
          iteration: 2,
          domains: [
            {
              domain_key: "std",
              name: "Standards",
              score: 0.4,
              iteration: 2,
              source_count: 0,
              missing_topics: ["retention"],
            },
          ],
          follow_up_queries: ["retention rules"],
        },
        51,
      ),
    ]);
    const rows = coverageRows(state);
    expect(rows.map((r) => r.key)).toEqual(["rec", "std"]);
    expect(rows[0].coverage).toBeNull();
    expect(rows[1].coverage?.score).toBe(0.4);
    expect(state.phase).toBe("researching");
    expect(state.iteration).toBe(2);
  });
});
