"use client";

import { Ban, CircleCheck, CircleX, Lightbulb, LoaderCircle, TriangleAlert } from "lucide-react";
import { motion } from "motion/react";

import { AgentSeal } from "@/components/agent/agent-seal";
import { Markdown } from "@/components/workspace/markdown";
import { nodeLabel } from "@/components/workspace/task-steps";
import { CitationChip, ClaimsPanel, SourceList, VerificationBadge } from "@/components/workspace/verification";
import {
  actionsOf,
  type ActionOutcome,
  type AvatarSpec,
  type Message,
  type TaskStep,
  verificationOf,
} from "@/lib/api/types";
import { timeAgo } from "@/lib/format";
import { ease } from "@/lib/motion";
import { cn } from "@/lib/utils";

const ACTION_META: Record<ActionOutcome["status"], { label: string; icon: typeof CircleCheck; tint: string }> = {
  executed: { label: "Done", icon: CircleCheck, tint: "tint-verified" },
  recommended: { label: "Recommended", icon: Lightbulb, tint: "tint-signal" },
  rejected: { label: "Rejected", icon: CircleX, tint: "tint-contradicted" },
  blocked: { label: "Blocked by guardrail", icon: Ban, tint: "tint-contradicted" },
  failed: { label: "Failed", icon: TriangleAlert, tint: "tint-contradicted" },
};

const enter = {
  initial: { opacity: 0, y: 10 },
  animate: { opacity: 1, y: 0 },
  transition: { duration: 0.4, ease: ease.outExpo },
};

export function UserMessage({ message }: { message: Message }) {
  return (
    <motion.li {...enter} className="flex justify-end">
      <div className="max-w-[85%] rounded-2xl rounded-br-md bg-foreground px-4 py-2.5 text-[15px] whitespace-pre-wrap text-background">
        {message.content}
      </div>
    </motion.li>
  );
}

export function AssistantMessage({
  message,
  agentName,
  avatar,
  onSelectRun,
  selected,
}: {
  message: Message;
  agentName: string;
  avatar: AvatarSpec;
  onSelectRun?: (taskRunId: string) => void;
  selected?: boolean;
}) {
  const verification = verificationOf(message);
  const actions = actionsOf(message);
  return (
    <motion.li {...enter} className="flex gap-3" data-testid="assistant-message">
      <AgentSeal avatar={avatar} name={agentName} size="sm" className="mt-1" />
      <article
        className={cn(
          "min-w-0 flex-1 overflow-hidden rounded-2xl rounded-tl-md border bg-card transition-shadow",
          selected && "border-[color-mix(in_oklch,var(--signal)_45%,var(--border))]",
        )}
      >
        <header className="flex flex-wrap items-center gap-2 border-b px-4 py-2">
          <span className="text-sm font-medium">{agentName}</span>
          <span className="font-mono text-[11px] text-muted-foreground">
            {timeAgo(message.created_at)}
            {message.persona_version ? ` · persona v${message.persona_version}` : ""}
          </span>
          <span className="ml-auto flex items-center gap-2">
            {verification && <VerificationBadge verification={verification} />}
            {message.task_run_id && onSelectRun && (
              <button
                type="button"
                onClick={() => onSelectRun(message.task_run_id as string)}
                className="rounded-md px-1.5 py-0.5 text-[11px] text-muted-foreground underline-offset-4 hover:text-foreground hover:underline"
              >
                Trace
              </button>
            )}
          </span>
        </header>
        <div className="flex flex-col gap-4 px-4 py-3.5">
          <Markdown
            text={message.content}
            className="text-[15px] leading-relaxed"
            renderCitation={(id, key) => <CitationChip key={key} id={id} verification={verification} />}
          />
          {verification?.status === "partially_verified" || verification?.status === "unverified" ? (
            <p className="tint-unverifiable flex gap-2 rounded-lg px-3 py-2 text-xs">
              <TriangleAlert className="mt-px size-3.5 shrink-0" aria-hidden />
              Some statements could not be confirmed against sources. They are marked below — don’t rely on them without
              checking.
            </p>
          ) : null}
          {actions.length > 0 && (
            <ul className="flex flex-col gap-1.5">
              {actions.map((action, i) => {
                const meta = ACTION_META[action.status];
                const Icon = meta.icon;
                return (
                  <li key={i} className="flex items-start gap-2 rounded-lg border px-3 py-2 text-sm">
                    <span className={cn("grid size-5 shrink-0 place-items-center rounded-full", meta.tint)}>
                      <Icon className="size-3" aria-hidden />
                    </span>
                    <div className="min-w-0">
                      <p>
                        <code className="font-mono text-[13px]">{action.tool}</code>{" "}
                        <span className="text-xs text-muted-foreground">· {meta.label}</span>
                      </p>
                      {action.detail && <p className="text-xs text-muted-foreground">{action.detail}</p>}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
          {verification && <ClaimsPanel verification={verification} />}
          {verification && <SourceList verification={verification} />}
        </div>
      </article>
    </motion.li>
  );
}

/** Placeholder answer while a task runs: shows the graph step the agent is on. */
export function PendingAnswer({
  agentName,
  avatar,
  step,
  status,
}: {
  agentName: string;
  avatar: AvatarSpec;
  step: TaskStep | null;
  status: string | null;
}) {
  const waiting = status === "awaiting_approval";
  const interrupted = status === "interrupted";
  return (
    <motion.li {...enter} className="flex gap-3" aria-live="polite" data-testid="pending-answer">
      <AgentSeal avatar={avatar} name={agentName} size="sm" className="mt-1" turning />
      <div className="relative min-w-0 flex-1 overflow-hidden rounded-2xl rounded-tl-md border border-dashed bg-card px-4 py-3">
        <span aria-hidden className="absolute inset-x-0 top-0 h-0.5 overflow-hidden">
          <span className="block h-full w-1/3 animate-scan bg-gradient-to-r from-transparent via-signal to-transparent" />
        </span>
        <p className="flex items-center gap-2 text-sm font-medium">
          {waiting ? (
            <span className="size-2 rounded-full bg-unverifiable" />
          ) : (
            <LoaderCircle className="size-4 animate-spin text-signal-ink" />
          )}
          {waiting
            ? "Waiting for your approval"
            : interrupted
              ? `${agentName} paused here — it resumes when unpaused or after studying`
              : step
                ? `${nodeLabel(step.node)}…`
                : `${agentName} is on it…`}
        </p>
        {step?.detail && !waiting && <p className="mt-1 text-xs text-muted-foreground">{step.detail}</p>}
      </div>
    </motion.li>
  );
}
