"use client";

import { ChevronRight, ScrollText } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Fragment, useState } from "react";

import { AgentSeal } from "@/components/agent/agent-seal";
import { Notice, Page, PageHeader } from "@/components/page/page";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { useAgents, useAudit } from "@/lib/api/queries";
import type { AuditEntry } from "@/lib/api/types";
import { formatDateTime, timeAgo } from "@/lib/format";
import { cn } from "@/lib/utils";

/** Audit action ids → plain language. Unknown actions fall back to a readable form of the id. */
const ACTIONS: Record<string, string> = {
  "agent.created": "Created agent",
  "agent.deleted": "Deleted agent",
  "agent.paused": "Paused agent",
  "agent.resumed": "Resumed agent",
  "agent.exported": "Exported bundle",
  "agent.imported": "Imported agent",
  "auth.owner_created": "Created owner account",
  "persona.version_created": "Published persona version",
  "guardrails.version_created": "Published guardrails version",
  "study.requested.study": "Requested study session",
  "study.requested.refresh": "Requested full refresh",
  "research.initial.completed": "Completed initial education",
  "research.study.completed": "Completed study session",
  "research.refresh.completed": "Completed full refresh",
  "task.requested": "Task requested",
  "tool.call": "Tool call",
  "action.executed": "Action executed",
  "action.recommended": "Action recommended",
  "action.rejected": "Action rejected",
  "action.blocked": "Action blocked by guardrail",
  "action.failed": "Action failed",
  "approval.approved": "Approved action",
  "approval.rejected": "Rejected action",
  "approval.expired": "Approval expired",
  "approval.auto_approved": "Auto-approved (Full Autonomy)",
  "knowledge.source_deleted": "Deleted knowledge source",
  "credential.set": "Set API key",
  "credential.deleted": "Removed API key",
  "telegram.link_code_created": "Created Telegram link code",
  "telegram.linked": "Linked Telegram chat",
  "telegram.unlinked": "Unlinked Telegram chat",
};

function actionLabel(action: string): string {
  return ACTIONS[action] ?? action.replace(/[._]/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}

function tone(action: string): string {
  if (
    action.includes("deleted") ||
    action.includes("rejected") ||
    action.includes("blocked") ||
    action.includes("failed")
  )
    return "bg-contradicted";
  if (action.startsWith("tool.") || action.startsWith("approval.") || action.startsWith("action."))
    return "bg-unverifiable";
  if (action.startsWith("persona.") || action.startsWith("guardrails.")) return "bg-signal";
  if (action.startsWith("study.") || action.startsWith("research.")) return "bg-studying";
  return "bg-muted-foreground";
}

export function ActivityScreen() {
  const params = useSearchParams();
  const router = useRouter();
  const agentFilter = params.get("agent");
  const agents = useAgents();
  const audit = useAudit(agentFilter);
  const byId = new Map((agents.data ?? []).map((a) => [a.id, a]));
  const [open, setOpen] = useState<number | null>(null);

  return (
    <Page>
      <PageHeader
        eyebrow="Audit trail"
        title="Activity"
        description="Every tool call, approval, study session, persona edit and guardrail change — newest first."
        actions={
          <Select
            value={agentFilter ?? "all"}
            onValueChange={(v) => router.replace(v === "all" ? "/activity" : `/activity?agent=${v}`)}
          >
            <SelectTrigger className="w-56" aria-label="Filter by agent">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All agents</SelectItem>
              {agents.data?.map((a) => (
                <SelectItem key={a.id} value={a.id}>
                  {a.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        }
      />

      {audit.isPending ? (
        <Skeleton className="h-96 rounded-2xl" />
      ) : audit.data?.length === 0 ? (
        <Notice icon={<ScrollText className="size-5" />} title="No activity yet" />
      ) : (
        <div className="surface overflow-hidden">
          <table className="w-full text-sm">
            <caption className="sr-only">Audit log entries</caption>
            <thead className="border-b bg-sunken/60 text-left">
              <tr>
                <th scope="col" className="eyebrow px-4 py-2.5 font-normal">
                  When
                </th>
                <th scope="col" className="eyebrow px-4 py-2.5 font-normal">
                  Event
                </th>
                <th scope="col" className="eyebrow hidden px-4 py-2.5 font-normal md:table-cell">
                  Agent
                </th>
                <th scope="col" className="eyebrow hidden px-4 py-2.5 font-normal sm:table-cell">
                  Actor
                </th>
                <th scope="col" className="w-10 px-2">
                  <span className="sr-only">Details</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {audit.data?.map((entry: AuditEntry) => {
                const agent = entry.agent_id ? byId.get(entry.agent_id) : undefined;
                const expanded = open === entry.id;
                const hasDetails = Object.keys(entry.details ?? {}).length > 0;
                return (
                  <Fragment key={entry.id}>
                    <tr className="border-b last:border-b-0">
                      <td
                        className="px-4 py-3 align-top font-mono text-xs whitespace-nowrap text-muted-foreground"
                        title={formatDateTime(entry.created_at)}
                      >
                        {timeAgo(entry.created_at)}
                      </td>
                      <td className="px-4 py-3 align-top">
                        <span className="flex items-center gap-2">
                          <span aria-hidden className={cn("size-1.5 shrink-0 rounded-full", tone(entry.action))} />
                          <span className="font-medium">{actionLabel(entry.action)}</span>
                        </span>
                        {entry.target && (
                          <span className="mt-0.5 block truncate pl-3.5 font-mono text-[11px] text-muted-foreground">
                            {entry.target}
                          </span>
                        )}
                      </td>
                      <td className="hidden px-4 py-3 align-top md:table-cell">
                        {agent ? (
                          <Link href={`/agents/${agent.id}`} className="inline-flex items-center gap-2 hover:underline">
                            <AgentSeal avatar={agent.avatar} name={agent.name} size="sm" className="!size-5" />
                            {agent.name}
                          </Link>
                        ) : (
                          <span className="text-muted-foreground">{entry.agent_id ? "Deleted agent" : "—"}</span>
                        )}
                      </td>
                      <td className="hidden px-4 py-3 align-top text-muted-foreground sm:table-cell">{entry.actor}</td>
                      <td className="px-2 py-2.5 align-top">
                        {hasDetails && (
                          <button
                            type="button"
                            aria-expanded={expanded}
                            aria-label={expanded ? "Hide details" : "Show details"}
                            onClick={() => setOpen(expanded ? null : entry.id)}
                            className="grid size-7 place-items-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground"
                          >
                            <ChevronRight className={cn("size-4 transition-transform", expanded && "rotate-90")} />
                          </button>
                        )}
                      </td>
                    </tr>
                    {expanded && (
                      <tr className="border-b bg-sunken/40">
                        <td colSpan={5} className="px-4 py-3">
                          <pre className="overflow-x-auto font-mono text-xs leading-relaxed whitespace-pre-wrap">
                            {JSON.stringify(entry.details, null, 2)}
                          </pre>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </Page>
  );
}
