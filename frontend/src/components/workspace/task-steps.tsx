"use client";

import { Check, ClipboardList, Cog, FileCheck2, Hand, LoaderCircle, PencilLine, Send, UserRound } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";

import type { TaskStep } from "@/lib/api/types";
import { timeAgo } from "@/lib/format";
import { ease } from "@/lib/motion";
import { cn } from "@/lib/utils";

/** Runtime graph nodes (backend/src/agent_factory/runtime/graph.py) in human terms. */
export const NODE_META: Record<string, { label: string; icon: typeof Cog }> = {
  load_agent: { label: "Briefing", icon: UserRound },
  plan_task: { label: "Planning", icon: ClipboardList },
  act: { label: "Working", icon: Cog },
  verify: { label: "Checking claims", icon: FileCheck2 },
  revise: { label: "Revising", icon: PencilLine },
  approval_gate: { label: "Approval gate", icon: Hand },
  deliver: { label: "Delivering", icon: Send },
};

export function nodeLabel(node: string): string {
  return NODE_META[node]?.label ?? node.replace(/_/g, " ");
}

/** Vertical list of graph steps; the newest pulses while the run is live. */
export function TaskSteps({ steps, live }: { steps: TaskStep[]; live: boolean }) {
  return (
    <ol className="flex flex-col" aria-live="polite">
      <AnimatePresence initial={false}>
        {steps.map((step, i) => {
          const meta = NODE_META[step.node] ?? { label: nodeLabel(step.node), icon: Cog };
          const Icon = meta.icon;
          const current = live && i === steps.length - 1;
          return (
            <motion.li
              key={`${step.node}-${step.at}-${i}`}
              initial={{ opacity: 0, x: -8 }}
              animate={{ opacity: 1, x: 0 }}
              transition={{ duration: 0.35, ease: ease.outExpo }}
              className="relative flex gap-3 pb-4 last:pb-0"
            >
              {i < steps.length - 1 && (
                <span aria-hidden className="absolute top-6 bottom-0 left-[11px] w-px bg-border" />
              )}
              <span
                className={cn(
                  "relative z-10 grid size-6 shrink-0 place-items-center rounded-full border",
                  current ? "border-signal bg-background text-signal-ink" : "bg-muted text-muted-foreground",
                )}
              >
                {current ? (
                  <LoaderCircle className="size-3 animate-spin" />
                ) : i < steps.length - 1 || !live ? (
                  <Check className="size-3" />
                ) : (
                  <Icon className="size-3" />
                )}
              </span>
              <div className="min-w-0 pt-0.5">
                <p className="flex items-baseline gap-2 text-sm font-medium">
                  {meta.label}
                  <span className="font-mono text-[10px] font-normal text-muted-foreground">{timeAgo(step.at)}</span>
                </p>
                {step.detail && <p className="text-xs break-words text-muted-foreground">{step.detail}</p>}
              </div>
            </motion.li>
          );
        })}
      </AnimatePresence>
    </ol>
  );
}
