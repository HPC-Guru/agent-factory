"use client";

import { Check } from "lucide-react";

import type { SourceType } from "@/lib/api/types";
import { SOURCE_TYPE_ORDER, SOURCE_TYPES } from "@/lib/domain";
import { cn } from "@/lib/utils";

/** Multi-select of research source types, as checkbox cards. At least one stays selected. */
export function SourceTypePicker({
  value,
  onChange,
  labelledBy,
}: {
  value: SourceType[];
  onChange: (value: SourceType[]) => void;
  labelledBy?: string;
}) {
  const toggle = (type: SourceType) => {
    const next = value.includes(type) ? value.filter((t) => t !== type) : [...value, type];
    if (next.length > 0) onChange(SOURCE_TYPE_ORDER.filter((t) => next.includes(t)));
  };
  return (
    <div role="group" aria-labelledby={labelledBy} className="grid gap-2.5 sm:grid-cols-2">
      {SOURCE_TYPE_ORDER.map((type) => {
        const meta = SOURCE_TYPES[type];
        const Icon = meta.icon;
        const checked = value.includes(type);
        const lastOne = checked && value.length === 1;
        return (
          <button
            key={type}
            type="button"
            role="checkbox"
            aria-checked={checked}
            aria-disabled={lastOne}
            title={lastOne ? "Keep at least one source type" : undefined}
            onClick={() => toggle(type)}
            className={cn(
              "flex items-start gap-3 rounded-xl border p-3.5 text-left transition-colors duration-200",
              checked
                ? "border-foreground/30 bg-card"
                : "border-dashed bg-transparent text-muted-foreground hover:bg-card",
            )}
          >
            <span
              className={cn(
                "grid size-8 shrink-0 place-items-center rounded-lg transition-colors",
                checked ? "tint-signal" : "bg-muted",
              )}
            >
              <Icon className="size-4" aria-hidden />
            </span>
            <span className="min-w-0 flex-1">
              <span className={cn("block text-sm font-medium", checked && "text-foreground")}>{meta.label}</span>
              <span className="block text-xs text-muted-foreground">{meta.description}</span>
            </span>
            <span
              aria-hidden
              className={cn(
                "mt-0.5 grid size-4 shrink-0 place-items-center rounded border transition-colors",
                checked ? "border-foreground bg-foreground text-background" : "border-input",
              )}
            >
              {checked && <Check className="size-3" strokeWidth={3} />}
            </span>
          </button>
        );
      })}
    </div>
  );
}
