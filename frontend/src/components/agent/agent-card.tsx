"use client";

import { ArrowUpRight, Hand } from "lucide-react";
import { motion } from "motion/react";
import Link from "next/link";

import { AgentSeal } from "@/components/agent/agent-seal";
import { StatusBadge } from "@/components/agent/status-badge";
import type { AgentSummary } from "@/lib/api/types";
import { AUTONOMY } from "@/lib/domain";
import { formatInt, timeAgo } from "@/lib/format";
import { rise } from "@/lib/motion";
import { cn } from "@/lib/utils";

export function AgentCard({ agent }: { agent: AgentSummary }) {
  const studying = agent.status === "studying";
  const href = studying || agent.persona_version === 0 ? `/agents/${agent.id}/education` : `/agents/${agent.id}`;
  return (
    <motion.li variants={rise} layout="position" className="list-none">
      <Link
        href={href}
        className={cn(
          "group relative flex h-full flex-col overflow-hidden rounded-2xl border bg-card p-5 transition-[transform,box-shadow,border-color] duration-300",
          "hover:-translate-y-0.5 hover:border-[color-mix(in_oklch,var(--signal)_45%,var(--border))] hover:shadow-[0_18px_40px_-24px_hsl(var(--shadow-color)/0.45)]",
          "focus-visible:-translate-y-0.5",
        )}
      >
        {studying && (
          <span aria-hidden className="absolute inset-x-0 top-0 h-0.5 overflow-hidden bg-studying/15">
            <span className="block h-full w-1/2 animate-scan bg-gradient-to-r from-transparent via-studying to-transparent" />
          </span>
        )}

        <div className="flex items-start gap-4">
          <AgentSeal avatar={agent.avatar} name={agent.name} size="lg" turning={studying} />
          <div className="min-w-0 flex-1 pt-1">
            <h3 className="display truncate text-[22px] font-medium">{agent.name}</h3>
            <p className="truncate text-sm text-muted-foreground">{agent.role_title || "Role being researched…"}</p>
          </div>
          <ArrowUpRight
            aria-hidden
            className="size-4 shrink-0 text-muted-foreground opacity-0 transition-all duration-300 group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:opacity-100"
          />
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-2">
          <StatusBadge status={agent.status} />
          {agent.pending_approvals > 0 && (
            <span className="tint-unverifiable inline-flex items-center gap-1 rounded-full px-2 py-1 text-xs font-medium">
              <Hand className="size-3" aria-hidden />
              {agent.pending_approvals} to approve
            </span>
          )}
        </div>

        <p className="mt-3 line-clamp-2 min-h-10 text-sm text-muted-foreground">
          {agent.role_summary || "Building its research plan from your job description."}
        </p>

        <dl className="mt-5 grid grid-cols-3 gap-px overflow-hidden rounded-xl border bg-border text-center">
          {[
            { label: "Sources", value: formatInt(agent.knowledge.sources) },
            { label: "Persona", value: agent.persona_version ? `v${agent.persona_version}` : "—" },
            { label: "Autonomy", value: AUTONOMY[agent.autonomy_level].label.split(" ")[0] },
          ].map((stat) => (
            <div key={stat.label} className="bg-sunken/60 px-2 py-2.5">
              <dt className="eyebrow !text-[10px]">{stat.label}</dt>
              <dd className="mt-0.5 truncate text-sm font-semibold tabular">{stat.value}</dd>
            </div>
          ))}
        </dl>

        <p className="mt-3 text-xs text-muted-foreground">Updated {timeAgo(agent.updated_at)}</p>
      </Link>
    </motion.li>
  );
}
