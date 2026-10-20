"use client";

import { GitCompareArrows, History, LoaderCircle, RotateCcw } from "lucide-react";
import { type ReactNode, useState } from "react";

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDateTime, timeAgo } from "@/lib/format";
import { cn } from "@/lib/utils";

export interface VersionRow {
  version: number;
  created_at: string;
  author: string;
  change_note: string;
}

/**
 * Version timeline with compare and rollback. Rollback is forward-only: it publishes a new
 * version whose content equals the chosen one, so history is never rewritten.
 */
export function VersionHistory({
  versions,
  current,
  noun,
  renderDiff,
  onRollback,
  rollingBack,
}: {
  versions: VersionRow[] | undefined;
  current: number;
  noun: string;
  /** Renders the diff between two distinct versions. */
  renderDiff: (from: number, to: number) => ReactNode;
  onRollback: (version: number) => void;
  rollingBack: boolean;
}) {
  const sorted = [...(versions ?? [])].sort((a, b) => b.version - a.version);
  const [from, setFrom] = useState<number | null>(null);
  const [to, setTo] = useState<number | null>(null);
  const [confirm, setConfirm] = useState<number | null>(null);

  const toV = to ?? sorted[0]?.version ?? null;
  const fromV = from ?? sorted[1]?.version ?? null;

  if (!versions) return <Skeleton className="h-80 rounded-2xl" />;

  return (
    <div className="grid gap-6 lg:grid-cols-[300px_minmax(0,1fr)]">
      <section aria-labelledby="versions-heading" className="surface self-start p-4">
        <h2 id="versions-heading" className="eyebrow mb-3 flex items-center gap-2">
          <History className="size-3.5" aria-hidden /> {sorted.length} versions
        </h2>
        <ol className="relative flex flex-col">
          {sorted.map((v, i) => {
            const isCurrent = v.version === current;
            const selected = v.version === toV || v.version === fromV;
            return (
              <li key={v.version} className="relative flex gap-3 pb-4 last:pb-0">
                {i < sorted.length - 1 && (
                  <span aria-hidden className="absolute top-6 bottom-0 left-[13px] w-px bg-border" />
                )}
                <span
                  className={cn(
                    "relative z-10 grid h-7 min-w-7 place-items-center rounded-full border px-1 font-mono text-[11px]",
                    isCurrent
                      ? "border-primary bg-primary text-primary-foreground"
                      : selected
                        ? "border-foreground/40 bg-raised"
                        : "bg-background text-muted-foreground",
                  )}
                >
                  v{v.version}
                </span>
                <div className="min-w-0 flex-1 pt-0.5">
                  <p className="line-clamp-2 text-sm">{v.change_note || "No note"}</p>
                  <p className="font-mono text-[11px] text-muted-foreground" title={formatDateTime(v.created_at)}>
                    {v.author} · {timeAgo(v.created_at)}
                  </p>
                  {!isCurrent && (
                    <Button
                      variant="link"
                      size="xs"
                      className="h-auto px-0 text-xs"
                      onClick={() => setConfirm(v.version)}
                    >
                      <RotateCcw className="size-3" /> Restore this version
                    </Button>
                  )}
                </div>
              </li>
            );
          })}
        </ol>
      </section>

      <section aria-labelledby="compare-heading" className="surface min-w-0 p-5">
        <div className="mb-5 flex flex-wrap items-center gap-2">
          <h2 id="compare-heading" className="mr-auto flex items-center gap-2 text-sm font-medium">
            <GitCompareArrows className="size-4 text-muted-foreground" aria-hidden /> Compare
          </h2>
          {sorted.length < 2 ? (
            <p className="text-sm text-muted-foreground">Only one version so far.</p>
          ) : (
            <>
              <Select value={fromV !== null ? String(fromV) : undefined} onValueChange={(v) => setFrom(Number(v))}>
                <SelectTrigger className="w-28" aria-label="Compare from version">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {sorted.map((v) => (
                    <SelectItem key={v.version} value={String(v.version)}>
                      v{v.version}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <span className="text-muted-foreground" aria-hidden>
                →
              </span>
              <Select value={toV !== null ? String(toV) : undefined} onValueChange={(v) => setTo(Number(v))}>
                <SelectTrigger className="w-28" aria-label="Compare to version">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {sorted.map((v) => (
                    <SelectItem key={v.version} value={String(v.version)}>
                      v{v.version}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </>
          )}
        </div>
        {sorted.length >= 2 &&
          (fromV === toV ? (
            <p className="text-sm text-muted-foreground">Pick two different versions.</p>
          ) : (
            fromV !== null && toV !== null && renderDiff(fromV, toV)
          ))}
      </section>

      <AlertDialog open={confirm !== null} onOpenChange={(open) => !open && setConfirm(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Restore v{confirm}?</AlertDialogTitle>
            <AlertDialogDescription>
              This publishes v{current + 1} with the same {noun} as v{confirm}. Nothing is deleted — you can roll
              forward again at any time.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              disabled={rollingBack}
              onClick={() => {
                if (confirm !== null) onRollback(confirm);
                setConfirm(null);
              }}
            >
              {rollingBack && <LoaderCircle className="animate-spin" />}
              Restore as v{current + 1}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
