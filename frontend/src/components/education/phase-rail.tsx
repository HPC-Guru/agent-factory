"use client";

import { Check, X } from "lucide-react";
import { motion } from "motion/react";

import { type Phase, PHASES, phaseIndex } from "@/lib/education";
import { cn } from "@/lib/utils";

/** Vertical stepper of the Factory graph's stages; the active one pulses. */
export function PhaseRail({ phase, live, iteration }: { phase: Phase; live: boolean; iteration: number }) {
  const current = phaseIndex(phase);
  return (
    <ol className="relative flex flex-col" aria-label="Education progress">
      {PHASES.map((step, i) => {
        const done = phase === "done" || i < current;
        const active = i === current && phase !== "done";
        const failed = phase === "failed" && i === Math.max(0, current);
        return (
          <li key={step.key} className="relative flex gap-3 pb-5 last:pb-0" aria-current={active ? "step" : undefined}>
            {i < PHASES.length - 1 && (
              <span aria-hidden className="absolute top-6 bottom-0 left-[11px] w-px bg-border">
                <motion.span
                  className="block w-full origin-top bg-signal"
                  initial={false}
                  animate={{ scaleY: done ? 1 : 0 }}
                  transition={{ duration: 0.5, ease: [0.16, 1, 0.3, 1] }}
                  style={{ height: "100%" }}
                />
              </span>
            )}
            <span
              className={cn(
                "relative z-10 grid size-6 shrink-0 place-items-center rounded-full border text-[10px] font-semibold transition-colors duration-300",
                done && "border-primary bg-primary text-primary-foreground",
                active && "border-signal bg-background text-signal-ink",
                failed && "border-contradicted bg-contradicted text-background",
                !done && !active && !failed && "bg-background text-muted-foreground",
              )}
            >
              {failed ? <X className="size-3" /> : done ? <Check className="size-3" strokeWidth={3} /> : i + 1}
              {active && live && (
                <span aria-hidden className="absolute inset-0 animate-signal-pulse rounded-full text-signal" />
              )}
            </span>
            <div className="min-w-0 pt-0.5">
              <p className={cn("text-sm font-medium", !done && !active && "text-muted-foreground")}>
                {step.label}
                {step.key === "researching" && iteration > 1 && (
                  <span className="ml-1.5 font-mono text-[11px] text-muted-foreground">pass {iteration}</span>
                )}
              </p>
              <p className="text-xs text-muted-foreground">{step.description}</p>
            </div>
          </li>
        );
      })}
    </ol>
  );
}
