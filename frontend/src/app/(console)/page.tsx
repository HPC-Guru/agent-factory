"use client";

import { Plus, Sparkles } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import { useMemo, useState } from "react";

import { AgentCard } from "@/components/agent/agent-card";
import { ImportDialog } from "@/components/agent/import-dialog";
import { StatusDot } from "@/components/agent/status-badge";
import { Page, PageHeader } from "@/components/page/page";
import { Button } from "@/components/ui/button";
import { Segmented } from "@/components/ui/segmented";
import { Skeleton } from "@/components/ui/skeleton";
import { useAgents } from "@/lib/api/queries";
import type { AgentStatus, AgentSummary } from "@/lib/api/types";
import { EXAMPLE_JOBS } from "@/lib/examples";
import { STATUS } from "@/lib/domain";
import { stagger } from "@/lib/motion";

type Filter = "all" | "ready" | "active" | "attention" | "paused";

const FILTERS: Record<Filter, (a: AgentSummary) => boolean> = {
  all: () => true,
  ready: (a) => a.status === "ready",
  active: (a) => a.status === "studying" || a.status === "working",
  attention: (a) => a.status === "awaiting_approval" || a.status === "failed" || a.pending_approvals > 0,
  paused: (a) => a.status === "paused",
};

const SUMMARY: AgentStatus[] = ["ready", "studying", "working", "awaiting_approval"];

export default function GalleryPage() {
  const agents = useAgents();
  const [filter, setFilter] = useState<Filter>("all");
  const list = useMemo(() => (agents.data ?? []).filter(FILTERS[filter]), [agents.data, filter]);
  const counts = useMemo(() => {
    const out: Partial<Record<AgentStatus, number>> = {};
    for (const a of agents.data ?? []) out[a.status] = (out[a.status] ?? 0) + 1;
    return out;
  }, [agents.data]);

  const total = agents.data?.length ?? 0;

  return (
    <Page wide>
      <PageHeader
        eyebrow={`Roster · ${total} ${total === 1 ? "agent" : "agents"}`}
        title="Your agents"
        description="Each agent studied its role from public sources and checks its work before it answers."
        actions={
          <>
            <ImportDialog />
            <Button asChild size="lg">
              <Link href="/agents/new">
                <Plus data-icon="inline-start" />
                New agent
              </Link>
            </Button>
          </>
        }
      />

      {agents.isPending && (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 3 }, (_, i) => (
            <Skeleton key={i} className="h-[268px] rounded-2xl" />
          ))}
        </div>
      )}

      {agents.data && total === 0 && <FirstAgent />}

      {agents.data && total > 0 && (
        <>
          <div className="mb-6 flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
            <dl className="grid grid-cols-2 gap-2 sm:flex sm:flex-wrap">
              {SUMMARY.map((status) => (
                <div key={status} className="flex items-center gap-2.5 rounded-xl border bg-card px-3.5 py-2">
                  <StatusDot status={status} />
                  <dt className="text-xs text-muted-foreground">{STATUS[status].label}</dt>
                  <dd className="ml-auto font-mono text-sm tabular sm:ml-1">{counts[status] ?? 0}</dd>
                </div>
              ))}
            </dl>
            <Segmented<Filter>
              label="Filter agents"
              value={filter}
              onChange={setFilter}
              className="self-start overflow-x-auto"
              options={[
                { value: "all", label: "All" },
                { value: "ready", label: "Ready" },
                { value: "active", label: "Active" },
                { value: "attention", label: "Needs you" },
                { value: "paused", label: "Paused" },
              ]}
            />
          </div>

          <motion.ul
            variants={stagger(0.05)}
            initial="hidden"
            animate="show"
            className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3"
            aria-live="polite"
          >
            <AnimatePresence mode="popLayout">
              {list.map((agent) => (
                <AgentCard key={agent.id} agent={agent} />
              ))}
            </AnimatePresence>
          </motion.ul>
          {list.length === 0 && (
            <p className="py-16 text-center text-sm text-muted-foreground">No agents match this filter.</p>
          )}
        </>
      )}
    </Page>
  );
}

function FirstAgent() {
  return (
    <div className="matrix relative overflow-hidden rounded-3xl border bg-sunken/50 px-6 py-14 sm:px-12">
      <div className="max-w-2xl">
        <p className="eyebrow mb-4">Commission your first agent</p>
        <h2 className="display text-4xl font-medium sm:text-5xl">
          Start with a job description. <span className="metallic">It does the reading.</span>
        </h2>
        <p className="mt-4 max-w-xl text-muted-foreground">
          The agent researches the role from public manuals, standards and guides, writes a cited persona, and reports
          for duty. Try one of these or paste your own.
        </p>
        <ul className="mt-8 flex flex-wrap gap-2">
          {EXAMPLE_JOBS.map((example) => (
            <li key={example.id}>
              <Link
                href={`/agents/new?example=${example.id}`}
                className="inline-flex items-center gap-2 rounded-full border bg-card px-3.5 py-2 text-sm transition-colors hover:border-signal hover:text-foreground"
              >
                <Sparkles className="size-3.5 text-signal-ink" aria-hidden />
                {example.title}
              </Link>
            </li>
          ))}
        </ul>
        <Button asChild size="lg" className="mt-8 h-10 px-4">
          <Link href="/agents/new">
            <Plus data-icon="inline-start" />
            Describe a job
          </Link>
        </Button>
      </div>
    </div>
  );
}
