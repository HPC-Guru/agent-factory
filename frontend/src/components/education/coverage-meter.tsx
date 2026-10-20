"use client";

import { motion } from "motion/react";

import { cn } from "@/lib/utils";

/**
 * Coverage of one knowledge domain: a bar filling to the judged score, with a notch at the
 * threshold that ends the research loop. Colour turns verdigris once the domain clears it.
 */
export function CoverageMeter({
  name,
  score,
  threshold,
  sources,
  pending,
  missing,
}: {
  name: string;
  score: number | null;
  threshold: number;
  sources: number;
  pending: boolean;
  missing: string[];
}) {
  const pct = Math.round((score ?? 0) * 100);
  const cleared = score !== null && score >= threshold;
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-baseline justify-between gap-3">
        <p className="truncate text-sm font-medium" title={name}>
          {name}
        </p>
        <p className="shrink-0 font-mono text-xs text-muted-foreground tabular">
          {score === null ? (pending ? "reading…" : "—") : `${pct}%`} · {sources} src
        </p>
      </div>
      <div
        role="meter"
        aria-label={`${name} coverage`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={pct}
        aria-valuetext={score === null ? "Not yet scored" : `${pct}% covered${cleared ? ", meets threshold" : ""}`}
        className="relative h-2 overflow-hidden rounded-full bg-muted"
      >
        {score === null && pending && (
          <span
            aria-hidden
            className="absolute inset-y-0 w-1/3 animate-scan bg-gradient-to-r from-transparent via-studying/50 to-transparent"
          />
        )}
        <motion.span
          className={cn("absolute inset-y-0 left-0 rounded-full", cleared ? "bg-verified" : "bg-signal")}
          initial={{ width: 0 }}
          animate={{ width: `${pct}%` }}
          transition={{ duration: 0.9, ease: [0.16, 1, 0.3, 1] }}
        />
        <span
          aria-hidden
          className="absolute inset-y-0 w-px bg-foreground/50"
          style={{ left: `${threshold * 100}%` }}
        />
      </div>
      {missing.length > 0 && !cleared && (
        <p className="text-xs text-muted-foreground">
          Filling: <span className="text-foreground/80">{missing.slice(0, 3).join(" · ")}</span>
        </p>
      )}
    </div>
  );
}
