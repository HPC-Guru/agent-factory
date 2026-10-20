"use client";

import { Check, Hand, LoaderCircle, X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useDecideApproval } from "@/lib/api/queries";
import type { Approval } from "@/lib/api/types";
import { formatDateTime, timeAgo } from "@/lib/format";
import { cn } from "@/lib/utils";

const STATUS_TINT: Record<Approval["status"], string> = {
  pending: "tint-unverifiable",
  approved: "tint-verified",
  rejected: "tint-contradicted",
  expired: "tint-muted",
};

/** An action waiting for a human decision, with its preview and arguments shown in full. */
export function ApprovalCard({ approval, showAgent = false }: { approval: Approval; showAgent?: boolean }) {
  const decide = useDecideApproval();
  const [note, setNote] = useState("");
  const [choice, setChoice] = useState<boolean | null>(null);
  const pending = approval.status === "pending";
  const args = Object.entries(approval.args ?? {});

  const submit = (approve: boolean) => {
    setChoice(approve);
    decide.mutate(
      { id: approval.id, approve, note: note.trim() },
      {
        onSuccess: () =>
          toast.success(approve ? "Approved — the agent will continue." : "Rejected — the agent was told why."),
      },
    );
  };

  return (
    <article
      className={cn("overflow-hidden rounded-2xl border bg-card", pending && "border-unverifiable/50")}
      aria-label={`Approval request: ${approval.tool}`}
    >
      <header className="flex flex-wrap items-center gap-2 border-b bg-sunken/50 px-4 py-2.5">
        <Hand className="size-4 text-unverifiable" aria-hidden />
        <p className="text-sm font-medium">
          {showAgent ? (
            <Link href={`/agents/${approval.agent_id}`} className="hover:underline">
              {approval.agent_name}
            </Link>
          ) : (
            "Approval needed"
          )}{" "}
          <span className="font-normal text-muted-foreground">wants to run</span>{" "}
          <code className="font-mono text-[13px]">{approval.tool}</code>
        </p>
        <span
          className={cn(
            "ml-auto rounded-full px-2 py-0.5 text-[11px] font-medium capitalize",
            STATUS_TINT[approval.status],
          )}
        >
          {approval.status}
        </span>
      </header>
      <div className="flex flex-col gap-3 p-4">
        {approval.preview && <p className="text-sm whitespace-pre-wrap">{approval.preview}</p>}
        {approval.rationale && (
          <p className="text-sm text-muted-foreground">
            <span className="font-medium text-foreground">Why: </span>
            {approval.rationale}
          </p>
        )}
        {args.length > 0 && (
          <dl className="grid gap-x-4 gap-y-1 rounded-lg bg-sunken px-3 py-2.5 font-mono text-xs sm:grid-cols-[auto_1fr]">
            {args.map(([key, value]) => (
              <div key={key} className="contents">
                <dt className="text-muted-foreground">{key}</dt>
                <dd className="break-all">{typeof value === "string" ? value : JSON.stringify(value)}</dd>
              </div>
            ))}
          </dl>
        )}
        {pending ? (
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
            <Input
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="Note for the agent (optional)"
              aria-label="Decision note"
              className="sm:flex-1"
            />
            <div className="flex gap-2">
              <Button variant="outline" onClick={() => submit(false)} disabled={decide.isPending}>
                {decide.isPending && choice === false ? <LoaderCircle className="animate-spin" /> : <X />}
                Reject
              </Button>
              <Button onClick={() => submit(true)} disabled={decide.isPending}>
                {decide.isPending && choice === true ? <LoaderCircle className="animate-spin" /> : <Check />}
                Approve
              </Button>
            </div>
          </div>
        ) : (
          <p className="text-xs text-muted-foreground">
            {approval.status === "expired" ? "Expired" : `${approval.status === "approved" ? "Approved" : "Rejected"}`}
            {approval.decided_by && ` by ${approval.decided_by}`}
            {approval.decision_channel && ` via ${approval.decision_channel}`}
            {approval.decided_at && ` · ${formatDateTime(approval.decided_at)}`}
            {approval.note && ` — “${approval.note}”`}
          </p>
        )}
        <p className="font-mono text-[11px] text-muted-foreground">requested {timeAgo(approval.requested_at)}</p>
      </div>
    </article>
  );
}
