"use client";

import {
  BookCheck,
  CircleAlert,
  Database,
  ExternalLink,
  Flag,
  Map as MapIcon,
  ScanSearch,
  ShieldCheck,
  Sparkles,
  UserPen,
} from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { type ReactNode, useMemo } from "react";

import { SOURCE_TYPES } from "@/lib/domain";
import type { EducationState, FoundSource, Gap, TimelineItem } from "@/lib/education";
import { hostOf } from "@/lib/format";
import { ease } from "@/lib/motion";
import { cn } from "@/lib/utils";

type FeedEntry =
  | { kind: "milestone"; id: number; item: TimelineItem }
  | { kind: "source"; id: number; source: FoundSource }
  | { kind: "gap"; id: number; gap: Gap };

/** Labels for backend `GapReason` values (backend/src/agent_factory/errors.py). */
export const GAP_REASONS: Record<string, string> = {
  robots_disallowed: "robots.txt disallows",
  access_restricted: "login or paywall",
  unsupported_content: "unsupported format",
  empty_content: "no readable text",
  fetch_failed: "couldn’t fetch",
  blocked_host: "blocked domain",
  transcript_unavailable: "transcript unavailable",
  source_type_disabled: "source type off",
  no_results: "no results",
  provider_failed: "provider error",
  low_coverage: "below coverage threshold",
  unsupported_claim: "claim not supported",
};

function Milestone({ item }: { item: TimelineItem }) {
  const p = item.payload;
  const n = (v: unknown) => (typeof v === "number" ? v : 0);
  let icon: ReactNode = <Sparkles />;
  let title: ReactNode = item.type;
  let body: ReactNode = null;
  let tone = "tint-muted";

  switch (item.type) {
    case "research.started":
      icon = <Flag />;
      title = String(p.message ?? "Education started");
      tone = "tint-studying";
      break;
    case "research.plan": {
      icon = <MapIcon />;
      const domains = Array.isArray(p.domains) ? (p.domains as { key: string; name: string; priority?: number }[]) : [];
      title = `Research plan: ${String(p.role_title ?? "role")}`;
      tone = "tint-studying";
      body = (
        <div className="mt-2 flex flex-col gap-2">
          <ul className="flex flex-wrap gap-1.5">
            {domains.map((d) => (
              <li key={d.key} className="rounded-md border bg-card px-2 py-0.5 text-xs">
                <span className="font-mono text-[10px] text-muted-foreground">P{d.priority ?? 3}</span> {d.name}
              </li>
            ))}
          </ul>
          {Array.isArray(p.competitors) && p.competitors.length > 0 && (
            <p className="text-xs text-muted-foreground">
              Best-in-class reference points: {(p.competitors as string[]).join(", ")}
            </p>
          )}
        </div>
      );
      break;
    }
    case "research.coverage": {
      icon = <ScanSearch />;
      const followUps = Array.isArray(p.follow_up_queries) ? (p.follow_up_queries as string[]) : [];
      title = `Coverage check — pass ${n(p.iteration)}`;
      body =
        followUps.length > 0 ? (
          <p className="mt-1 text-xs text-muted-foreground">
            Going back for: <span className="text-foreground/80">{followUps.slice(0, 4).join(" · ")}</span>
          </p>
        ) : (
          <p className="mt-1 text-xs text-muted-foreground">Every domain judged; research complete.</p>
        );
      break;
    }
    case "research.knowledge_built":
      icon = <Database />;
      title = "Knowledge base written";
      body = (
        <p className="mt-1 text-xs text-muted-foreground">
          {n(p.sources_stored)} sources ({n(p.new_sources)} new) · {n(p.chunks_added)} passages added ·{" "}
          {n(p.duplicates_merged)} duplicates merged
        </p>
      );
      break;
    case "persona.synthesized":
      icon = <UserPen />;
      title = p.changed === false ? "Persona unchanged — nothing new to add" : "Persona drafted from evidence";
      if (p.changed !== false)
        body = (
          <p className="mt-1 text-xs text-muted-foreground">
            {n(p.claims)} knowledge claims · {n(p.capabilities)} capabilities
          </p>
        );
      break;
    case "persona.validated": {
      icon = <ShieldCheck />;
      tone = n(p.removed) > 0 ? "tint-unverifiable" : "tint-verified";
      title = `Validation: ${n(p.kept)} of ${n(p.checked)} claims traced to sources`;
      const removed = Array.isArray(p.removed_claims) ? (p.removed_claims as (string | { statement?: string })[]) : [];
      if (removed.length)
        body = (
          <ul className="mt-1.5 flex flex-col gap-1 text-xs text-muted-foreground">
            {removed.slice(0, 4).map((r, i) => (
              <li key={i} className="line-through decoration-contradicted/60">
                {typeof r === "string" ? r : r.statement}
              </li>
            ))}
          </ul>
        );
      break;
    }
    case "agent.ready":
      icon = <BookCheck />;
      tone = "tint-verified";
      title = String(p.message ?? "Ready for duty");
      break;
    case "study.completed":
      icon = <BookCheck />;
      tone = "tint-verified";
      title = String(p.message || "Study session complete");
      break;
    case "research.failed":
      icon = <CircleAlert />;
      tone = "tint-contradicted";
      title = "Research stopped";
      body = <p className="mt-1 text-xs">{String(p.error ?? "")}</p>;
      break;
    default:
      break;
  }

  return (
    <div className="flex gap-3">
      <span className={cn("grid size-7 shrink-0 place-items-center rounded-lg [&_svg]:size-3.5", tone)}>{icon}</span>
      <div className="min-w-0 flex-1 pt-1">
        <p className="text-sm font-medium">{title}</p>
        {body}
      </div>
    </div>
  );
}

function SourceRow({ source, domainName }: { source: FoundSource; domainName: string }) {
  const meta = SOURCE_TYPES[source.sourceType] ?? SOURCE_TYPES.web;
  const Icon = meta.icon;
  return (
    <div className="group flex gap-3 rounded-xl border bg-card p-3 transition-colors hover:border-foreground/20">
      <span className="tint-signal grid size-7 shrink-0 place-items-center rounded-lg">
        <Icon className="size-3.5" aria-hidden />
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex items-start justify-between gap-3">
          <a
            href={source.url}
            target="_blank"
            rel="noreferrer noopener"
            className="line-clamp-1 text-sm font-medium underline-offset-4 hover:underline"
          >
            {source.title}
          </a>
          <ExternalLink
            className="mt-0.5 size-3.5 shrink-0 text-muted-foreground opacity-0 transition-opacity group-hover:opacity-100"
            aria-hidden
          />
        </div>
        <p className="mt-0.5 flex flex-wrap items-center gap-x-2 font-mono text-[11px] text-muted-foreground">
          <span>{hostOf(source.url)}</span>
          <span aria-hidden>·</span>
          <span>{domainName}</span>
          {source.iteration > 1 && (
            <>
              <span aria-hidden>·</span>
              <span>pass {source.iteration}</span>
            </>
          )}
        </p>
        {source.summary && <p className="mt-1.5 line-clamp-2 text-xs text-muted-foreground">{source.summary}</p>}
      </div>
    </div>
  );
}

function GapRow({ gap, domainName }: { gap: Gap; domainName: string }) {
  return (
    <div className="flex items-start gap-3 rounded-xl border border-dashed border-unverifiable/45 px-3 py-2.5">
      <span className="tint-unverifiable grid size-7 shrink-0 place-items-center rounded-lg">
        <CircleAlert className="size-3.5" aria-hidden />
      </span>
      <div className="min-w-0 pt-0.5">
        <p className="text-sm">{gap.description}</p>
        <p className="font-mono text-[11px] text-muted-foreground">
          gap · {domainName} · {GAP_REASONS[gap.reason] ?? gap.reason.replace(/_/g, " ")}
        </p>
      </div>
    </div>
  );
}

/** Interleaved, newest-first feed of milestones, sources found and gaps recorded. */
export function ResearchFeed({ state, filter }: { state: EducationState; filter: "all" | "sources" | "gaps" }) {
  const domainNames = useMemo(
    () => Object.fromEntries(state.domains.map((d) => [d.key, d.name])) as Record<string, string>,
    [state.domains],
  );
  const entries = useMemo(() => {
    const list: FeedEntry[] = [];
    if (filter === "all") for (const item of state.timeline) list.push({ kind: "milestone", id: item.id, item });
    if (filter !== "gaps") for (const source of state.sources) list.push({ kind: "source", id: source.id, source });
    if (filter !== "sources") for (const gap of state.gaps) list.push({ kind: "gap", id: gap.id, gap });
    return list.sort((a, b) => b.id - a.id);
  }, [state, filter]);

  if (entries.length === 0) {
    return <p className="py-10 text-center text-sm text-muted-foreground">Nothing here yet.</p>;
  }

  return (
    <ol className="flex flex-col gap-2.5" aria-live="polite" aria-relevant="additions">
      <AnimatePresence initial={false}>
        {entries.map((entry) => (
          <motion.li
            key={`${entry.kind}-${entry.id}`}
            layout="position"
            initial={{ opacity: 0, y: -10, scale: 0.98 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            transition={{ duration: 0.4, ease: ease.outExpo }}
            className={entry.kind === "milestone" ? "py-1.5" : undefined}
          >
            {entry.kind === "milestone" && <Milestone item={entry.item} />}
            {entry.kind === "source" && (
              <SourceRow source={entry.source} domainName={domainNames[entry.source.domain] ?? entry.source.domain} />
            )}
            {entry.kind === "gap" && (
              <GapRow gap={entry.gap} domainName={domainNames[entry.gap.domain] ?? entry.gap.domain} />
            )}
          </motion.li>
        ))}
      </AnimatePresence>
    </ol>
  );
}
