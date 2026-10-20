"use client";

import { useQueryClient } from "@tanstack/react-query";
import { BookOpenCheck, CircleAlert, History, Radio } from "lucide-react";
import { useMemo, useState } from "react";

import { useAgentId } from "@/components/agent/agent-frame";
import { StudyDialog } from "@/components/agent/study-dialog";
import { CoverageMeter } from "@/components/education/coverage-meter";
import { PhaseRail } from "@/components/education/phase-rail";
import { ReadyForDuty } from "@/components/education/ready-for-duty";
import { ResearchFeed } from "@/components/education/research-feed";
import { Page } from "@/components/page/page";
import { Button } from "@/components/ui/button";
import { Segmented } from "@/components/ui/segmented";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { useEventStream } from "@/hooks/use-event-stream";
import { keys, useAgent, useResearchRuns, useRunEvents, useSettingsInfo } from "@/lib/api/queries";
import { learningOf, type ResearchRun } from "@/lib/api/types";
import { coverageRows, deriveEducation } from "@/lib/education";
import type { StreamEvent } from "@/lib/events";
import { formatDateTime, formatUsd, pluralize, timeAgo } from "@/lib/format";
import { cn } from "@/lib/utils";

const ACTIVE = new Set(["queued", "running", "interrupted"]);
const CELEBRATE_WINDOW_MS = 10 * 60_000;
const CELEBRATED_KEY = "af-celebrated";

/** Runs whose Ready moment this browser session has already shown (survives navigation). */
function wasCelebrated(runId: string): boolean {
  try {
    return (sessionStorage.getItem(CELEBRATED_KEY) ?? "").split(",").includes(runId);
  } catch {
    return false;
  }
}

function markCelebrated(runId: string): void {
  try {
    const seen = (sessionStorage.getItem(CELEBRATED_KEY) ?? "").split(",").filter(Boolean);
    sessionStorage.setItem(CELEBRATED_KEY, [...seen.slice(-50), runId].join(","));
  } catch {
    // Storage unavailable: the moment may show again on a revisit, which is harmless.
  }
}

function runLabel(run: ResearchRun): string {
  if (run.kind === "initial") return "Initial education";
  if (run.kind === "refresh") return "Full refresh";
  return `Study: ${run.topic ?? "topic"}`;
}

export default function EducationPage() {
  const agentId = useAgentId();
  const qc = useQueryClient();
  const agent = useAgent(agentId);
  const runs = useResearchRuns(agentId);
  const settings = useSettingsInfo();
  const threshold = settings.data?.research_limits.coverage_threshold ?? 0.7;

  const [pinnedRun, setPinnedRun] = useState<string | null>(null);
  const latest = runs.data?.[0] ?? null;
  const runId = pinnedRun ?? latest?.id ?? null;
  const run = runs.data?.find((r) => r.id === runId) ?? null;
  const history = useRunEvents(agentId, runId);

  // Live events are kept per run, so switching runs never mixes timelines.
  const [liveBuffer, setLive] = useState<{ run: string | null; events: StreamEvent[] }>({ run: null, events: [] });
  // Captured once at mount; decides whether a completed run is recent enough to celebrate.
  const [openedAt] = useState(() => Date.now());
  const [dismissed, setDismissed] = useState<ReadonlySet<string>>(() => new Set());
  const [filter, setFilter] = useState<"all" | "sources" | "gaps">("all");

  const onEvent = (event: StreamEvent) => {
    if (event.type === "research.started" && event.run_id !== runId) {
      // A new study or refresh began: follow it unless the user pinned an older run.
      void qc.invalidateQueries({ queryKey: keys.research(agentId) });
      setPinnedRun(null);
      return;
    }
    if (event.run_id !== runId) return;
    setLive((prev) =>
      prev.run === runId ? { run: runId, events: [...prev.events, event] } : { run: runId, events: [event] },
    );
    if (event.type === "agent.ready" || event.type === "study.completed" || event.type === "research.failed") {
      void qc.invalidateQueries({ queryKey: keys.research(agentId) });
      void qc.invalidateQueries({ queryKey: keys.agent(agentId) });
    }
  };

  const historyLoaded = history.isSuccess || !runId;
  const lastHistoryId = history.data?.at(-1)?.id ?? 0;
  const stream = useEventStream(historyLoaded ? `/api/agents/${agentId}/events` : null, onEvent, {
    after: lastHistoryId,
  });

  const state = useMemo(
    () =>
      deriveEducation([
        ...((history.data ?? []) as StreamEvent[]),
        ...(liveBuffer.run === runId ? liveBuffer.events : []),
      ]),
    [history.data, liveBuffer, runId],
  );
  const rows = coverageRows(state);

  // The Ready moment is derived from state, not from a live event: research can finish before
  // this page subscribes (fast providers), and the event then arrives with the history instead.
  const readyAt = state.timeline.find((item) => item.type === "agent.ready")?.at;
  const celebrate = Boolean(
    runId &&
    readyAt &&
    Date.parse(readyAt) >= openedAt - CELEBRATE_WINDOW_MS &&
    !dismissed.has(runId) &&
    !wasCelebrated(runId),
  );
  const closeCelebration = () => {
    if (!runId) return;
    markCelebrated(runId);
    setDismissed((prev) => new Set(prev).add(runId));
  };
  const running = run ? ACTIVE.has(run.status) : false;
  const learning = learningOf(run);
  const a = agent.data;

  if (runs.isPending || !a) {
    return (
      <Page wide>
        <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_340px]">
          <Skeleton className="h-[520px] rounded-2xl" />
          <Skeleton className="h-[520px] rounded-2xl" />
        </div>
      </Page>
    );
  }

  return (
    <Page wide>
      <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-3">
          <span
            className={cn(
              "inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium",
              running ? "tint-studying" : "tint-muted",
            )}
          >
            <Radio className={cn("size-3.5", running && "animate-pulse")} aria-hidden />
            {running ? (stream === "open" ? "Live" : "Connecting…") : "Replay"}
          </span>
          {runs.data && runs.data.length > 1 ? (
            <Select value={runId ?? undefined} onValueChange={(v) => setPinnedRun(v === latest?.id ? null : v)}>
              <SelectTrigger className="w-[280px]" aria-label="Research run">
                <History className="size-4 text-muted-foreground" aria-hidden />
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {runs.data.map((r) => (
                  <SelectItem key={r.id} value={r.id}>
                    {runLabel(r)} · {timeAgo(r.created_at)}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          ) : (
            run && <p className="text-sm font-medium">{runLabel(run)}</p>
          )}
        </div>
        {run && (
          <p className="font-mono text-xs text-muted-foreground tabular">
            {formatDateTime(run.started_at ?? run.created_at)} · {pluralize(run.tokens_used, "token")} ·{" "}
            {formatUsd(run.cost_usd)}
          </p>
        )}
      </div>

      {!run && (
        <div className="surface p-8 text-center">
          <p className="display text-2xl">No research yet</p>
          <p className="mt-1 text-sm text-muted-foreground">Send the agent to study to start a run.</p>
        </div>
      )}

      {run && (
        <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_340px]">
          <section aria-labelledby="feed-heading" className="min-w-0">
            {state.phase === "failed" && (
              <div role="alert" className="tint-contradicted mb-5 flex gap-3 rounded-xl px-4 py-3">
                <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
                <div>
                  <p className="text-sm font-medium">Research stopped</p>
                  <p className="text-sm opacity-90">{state.failure ?? run.error}</p>
                </div>
              </div>
            )}

            {state.phase === "done" && run.kind !== "initial" && learning && (
              <div className="surface mb-6 overflow-hidden">
                <div className="flex items-center gap-3 border-b bg-sunken/60 px-5 py-3">
                  <BookOpenCheck className="size-4 text-verified" aria-hidden />
                  <p className="text-sm font-medium">What {a.name} learned</p>
                  <span className="ml-auto font-mono text-xs text-muted-foreground">
                    persona v{learning.persona_version}
                  </span>
                </div>
                <div className="grid gap-4 p-5 text-sm">
                  {run.learned_summary && <p>{run.learned_summary}</p>}
                  {learning.new_claims.length > 0 && (
                    <ul className="flex flex-col gap-1.5">
                      {learning.new_claims.map((claim) => (
                        <li key={claim} className="flex gap-2">
                          <span aria-hidden className="mt-2 size-1.5 shrink-0 rounded-full bg-verified" />
                          {claim}
                        </li>
                      ))}
                    </ul>
                  )}
                  {learning.gaps.length > 0 && (
                    <p className="text-xs text-muted-foreground">Still open: {learning.gaps.join(" · ")}</p>
                  )}
                </div>
              </div>
            )}

            <div className="mb-4 flex items-center justify-between gap-3">
              <h2 id="feed-heading" className="display text-2xl font-medium">
                Research timeline
              </h2>
              <Segmented
                label="Show"
                value={filter}
                onChange={setFilter}
                options={[
                  { value: "all", label: "All" },
                  { value: "sources", label: `Sources ${state.sources.length}` },
                  { value: "gaps", label: `Gaps ${state.gaps.length}` },
                ]}
              />
            </div>
            {history.isPending && runId ? (
              <div className="flex flex-col gap-2.5">
                {Array.from({ length: 5 }, (_, i) => (
                  <Skeleton key={i} className="h-16 rounded-xl" />
                ))}
              </div>
            ) : (
              <ResearchFeed state={state} filter={filter} />
            )}
          </section>

          <aside className="flex flex-col gap-5 lg:sticky lg:top-6 lg:self-start">
            <div className="surface p-5">
              <p className="eyebrow mb-4">Progress</p>
              <PhaseRail phase={state.phase} live={running} iteration={state.iteration} />
            </div>

            <div className="surface p-5">
              <div className="mb-4 flex items-baseline justify-between">
                <p className="eyebrow">Coverage by domain</p>
                <p className="font-mono text-[11px] text-muted-foreground">target {Math.round(threshold * 100)}%</p>
              </div>
              {rows.length === 0 ? (
                <p className="text-sm text-muted-foreground">Domains appear once the plan is ready.</p>
              ) : (
                <div className="flex flex-col gap-4">
                  {rows.map((row) => (
                    <CoverageMeter
                      key={row.key}
                      name={row.name}
                      score={row.coverage?.score ?? null}
                      threshold={threshold}
                      sources={row.coverage?.source_count ?? row.found}
                      pending={running}
                      missing={row.coverage?.missing_topics ?? []}
                    />
                  ))}
                </div>
              )}
            </div>

            <dl className="grid grid-cols-3 gap-px overflow-hidden rounded-xl border bg-border text-center">
              {[
                { label: "Sources", value: state.sources.length },
                { label: "Gaps", value: state.gaps.length },
                { label: "Skipped", value: state.skipped.length },
              ].map((s) => (
                <div key={s.label} className="bg-card px-2 py-3">
                  <dd className="display text-2xl tabular">{s.value}</dd>
                  <dt className="eyebrow !text-[10px]">{s.label}</dt>
                </div>
              ))}
            </dl>

            {state.skipped.length > 0 && (
              <details className="group rounded-xl border bg-card px-4 py-3 text-sm">
                <summary className="cursor-pointer list-none font-medium marker:hidden">
                  Why {pluralize(state.skipped.length, "page was", "pages were")} skipped
                </summary>
                <ul className="mt-3 flex flex-col gap-2 text-xs text-muted-foreground">
                  {state.skipped.slice(0, 30).map((s) => (
                    <li key={s.id} className="break-all">
                      <span className="text-foreground/80">{s.reason.replace(/_/g, " ")}</span> — {s.url}
                    </li>
                  ))}
                </ul>
              </details>
            )}

            {a.persona_version > 0 && !running && (
              <StudyDialog
                agentId={agentId}
                agentName={a.name}
                trigger={
                  <Button variant="outline" className="w-full">
                    <BookOpenCheck data-icon="inline-start" />
                    Study something new
                  </Button>
                }
              />
            )}
          </aside>
        </div>
      )}

      <ReadyForDuty
        open={celebrate}
        onClose={closeCelebration}
        agentId={agentId}
        name={a.name}
        avatar={a.avatar}
        personaVersion={state.ready?.personaVersion ?? a.persona_version}
        stats={{
          sources: state.ready?.sources ?? state.sources.length,
          claims: state.ready?.claims ?? 0,
          gaps: state.ready?.gaps ?? state.gaps.length,
        }}
      />
    </Page>
  );
}
