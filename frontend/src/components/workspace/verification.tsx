"use client";

import {
  ChevronDown,
  CircleCheck,
  CircleHelp,
  CircleX,
  ExternalLink,
  ShieldCheck,
  ShieldQuestion,
  ShieldX,
} from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";

import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import type { ClaimLabel, VerificationPayload, VerificationStatus } from "@/lib/api/types";
import { CLAIM, VERIFICATION } from "@/lib/domain";
import { hostOf } from "@/lib/format";
import { ease } from "@/lib/motion";
import { cn } from "@/lib/utils";

const STATUS_ICON: Record<VerificationStatus, typeof ShieldCheck> = {
  verified: ShieldCheck,
  partially_verified: ShieldQuestion,
  unverified: ShieldX,
  no_claims: ShieldCheck,
};

const CLAIM_ICON: Record<ClaimLabel, typeof CircleCheck> = {
  supported: CircleCheck,
  contradicted: CircleX,
  unverifiable: CircleHelp,
};

export function VerificationBadge({ verification }: { verification: VerificationPayload }) {
  const meta = VERIFICATION[verification.status];
  const Icon = STATUS_ICON[verification.status];
  const r = verification.report;
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span
          tabIndex={0}
          className={cn("inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold", meta.tint)}
          data-testid="verification-badge"
          data-status={verification.status}
        >
          <Icon className="size-3.5" aria-hidden />
          {meta.label}
          {r.claims.length > 0 && (
            <span className="font-mono font-normal opacity-80">
              {r.supported}/{r.claims.length}
            </span>
          )}
        </span>
      </TooltipTrigger>
      <TooltipContent className="max-w-64">
        {meta.description}
        {r.revise_loops > 0 && ` Revised ${r.revise_loops}× after contradictions were found.`}
      </TooltipContent>
    </Tooltip>
  );
}

/** Expandable claim-by-claim breakdown: label, rationale, and the evidence each judgement used. */
export function ClaimsPanel({ verification }: { verification: VerificationPayload }) {
  const claims = verification.report.claims;
  const flagged = claims.filter((c) => c.label !== "supported").length;
  const [open, setOpen] = useState(flagged > 0);
  if (claims.length === 0) return null;
  return (
    <div className="rounded-xl border bg-sunken/50">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="flex w-full items-center gap-2 px-3.5 py-2.5 text-left text-xs font-medium"
      >
        <span className="eyebrow !tracking-[0.1em]">Claims checked</span>
        <span className="font-mono text-muted-foreground">
          {verification.report.supported} supported
          {verification.report.contradicted > 0 && ` · ${verification.report.contradicted} contradicted`}
          {verification.report.unverifiable > 0 && ` · ${verification.report.unverifiable} unverifiable`}
        </span>
        <ChevronDown
          className={cn("ml-auto size-4 transition-transform duration-300", open && "rotate-180")}
          aria-hidden
        />
      </button>
      <AnimatePresence initial={false}>
        {open && (
          <motion.ol
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.3, ease: ease.outExpo }}
            className="overflow-hidden"
          >
            {claims.map((claim, i) => {
              const meta = CLAIM[claim.label];
              const Icon = CLAIM_ICON[claim.label];
              return (
                <li key={i} className="border-t px-3.5 py-3">
                  <div className="flex gap-2.5">
                    <span className={cn("mt-0.5 grid size-5 shrink-0 place-items-center rounded-full", meta.tint)}>
                      <Icon className="size-3" aria-hidden />
                    </span>
                    <div className="min-w-0 flex-1">
                      <p
                        className={cn(
                          "text-sm",
                          claim.label === "contradicted" && "line-through decoration-contradicted/50",
                        )}
                      >
                        {claim.text}
                      </p>
                      <p className="mt-0.5 text-xs text-muted-foreground">
                        <span className="font-medium">{meta.label}.</span> {claim.rationale}
                      </p>
                      {claim.evidence.length > 0 && (
                        <ul className="mt-2 flex flex-wrap gap-1.5">
                          {claim.evidence.slice(0, 4).map((e) => (
                            <li key={e.id + e.url}>
                              <a
                                href={e.url}
                                target="_blank"
                                rel="noreferrer noopener"
                                title={e.excerpt}
                                className="inline-flex max-w-64 items-center gap-1 rounded-md border bg-card px-1.5 py-0.5 text-[11px] text-muted-foreground hover:text-foreground"
                              >
                                <span className="font-mono text-signal-ink">{e.id}</span>
                                <span className="truncate">{hostOf(e.url)}</span>
                                <span className="text-[10px] uppercase opacity-70">
                                  {e.origin === "web" ? "web" : "kb"}
                                </span>
                              </a>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  </div>
                </li>
              );
            })}
          </motion.ol>
        )}
      </AnimatePresence>
    </div>
  );
}

export function SourceList({ verification }: { verification: VerificationPayload }) {
  if (verification.sources.length === 0) return null;
  return (
    <div>
      <p className="eyebrow mb-2">Sources</p>
      <ol className="flex flex-col gap-1">
        {verification.sources.map((s) => (
          <li key={s.id} id={`src-${s.id}`} className="flex min-w-0 items-center gap-2 text-xs">
            <span className="w-7 shrink-0 font-mono text-signal-ink">{s.id}</span>
            <a
              href={s.url}
              target="_blank"
              rel="noreferrer noopener"
              className="group inline-flex min-w-0 items-center gap-1 text-muted-foreground hover:text-foreground"
            >
              <span className="truncate">{s.title || hostOf(s.url)}</span>
              <span className="shrink-0 font-mono text-[10px] opacity-70">{hostOf(s.url)}</span>
              <ExternalLink className="size-3 shrink-0 opacity-0 group-hover:opacity-100" aria-hidden />
            </a>
          </li>
        ))}
      </ol>
    </div>
  );
}

/** Inline [E3] citation chip; hover shows the source, click opens it. */
export function CitationChip({ id, verification }: { id: string; verification: VerificationPayload | null }) {
  const source = verification?.sources.find((s) => s.id === id);
  const chip = (
    <span className="mx-0.5 inline-flex h-[18px] items-center rounded-[5px] bg-[color-mix(in_oklch,var(--signal)_16%,transparent)] px-1 align-[1px] font-mono text-[10px] font-semibold text-signal-ink">
      {id}
    </span>
  );
  if (!source) return chip;
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <a href={source.url} target="_blank" rel="noreferrer noopener" aria-label={`Source ${id}: ${source.title}`}>
          {chip}
        </a>
      </TooltipTrigger>
      <TooltipContent className="max-w-72">
        <p className="font-medium">{source.title}</p>
        <p className="opacity-80">{hostOf(source.url)}</p>
      </TooltipContent>
    </Tooltip>
  );
}
