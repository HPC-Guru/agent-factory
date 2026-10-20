"use client";

import { Check } from "lucide-react";
import { useRef, type KeyboardEvent } from "react";

import type { AutonomyLevel } from "@/lib/api/types";
import { AUTONOMY, AUTONOMY_ORDER } from "@/lib/domain";
import { cn } from "@/lib/utils";

function Gauge({ level, active }: { level: number; active: boolean }) {
  return (
    <span aria-hidden className="flex items-end gap-0.5">
      {[0, 1, 2].map((i) => (
        <span
          key={i}
          className={cn(
            "w-1.5 rounded-sm transition-colors duration-300",
            i <= level ? (active ? "bg-signal" : "bg-foreground/45") : "bg-border",
          )}
          style={{ height: 6 + i * 4 }}
        />
      ))}
    </span>
  );
}

/** Three-way choice of autonomy level, as cards with the trade-off spelled out. */
export function AutonomyPicker({
  value,
  onChange,
  className,
  labelledBy,
}: {
  value: AutonomyLevel;
  onChange: (value: AutonomyLevel) => void;
  className?: string;
  labelledBy?: string;
}) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const index = AUTONOMY_ORDER.indexOf(value);
  const onKey = (event: KeyboardEvent) => {
    const delta =
      event.key === "ArrowRight" || event.key === "ArrowDown"
        ? 1
        : event.key === "ArrowLeft" || event.key === "ArrowUp"
          ? -1
          : 0;
    if (!delta) return;
    event.preventDefault();
    const next = (index + delta + AUTONOMY_ORDER.length) % AUTONOMY_ORDER.length;
    onChange(AUTONOMY_ORDER[next]);
    refs.current[next]?.focus();
  };

  return (
    <div role="radiogroup" aria-labelledby={labelledBy} className={cn("grid gap-2.5 sm:grid-cols-3", className)}>
      {AUTONOMY_ORDER.map((level, i) => {
        const meta = AUTONOMY[level];
        const active = level === value;
        return (
          <button
            key={level}
            ref={(el) => {
              refs.current[i] = el;
            }}
            type="button"
            role="radio"
            aria-checked={active}
            tabIndex={active ? 0 : -1}
            onClick={() => onChange(level)}
            onKeyDown={onKey}
            className={cn(
              "relative flex flex-col items-start gap-2 rounded-xl border p-4 text-left transition-[border-color,background-color,box-shadow] duration-200",
              active
                ? "border-signal bg-[color-mix(in_oklch,var(--signal)_7%,var(--card))] shadow-[0_0_0_3px_color-mix(in_oklch,var(--signal)_18%,transparent)]"
                : "bg-card hover:border-foreground/25",
            )}
          >
            <span className="flex w-full items-center justify-between">
              <Gauge level={i} active={active} />
              <span
                className={cn(
                  "grid size-4 place-items-center rounded-full border transition-colors",
                  active ? "border-primary bg-primary text-primary-foreground" : "border-input",
                )}
              >
                {active && <Check className="size-2.5" strokeWidth={3} />}
              </span>
            </span>
            <span className="font-medium">{meta.label}</span>
            <span className="eyebrow !text-[10px] !tracking-[0.12em]">{meta.short}</span>
            <span className="text-[13px] leading-snug text-muted-foreground">{meta.description}</span>
          </button>
        );
      })}
    </div>
  );
}
