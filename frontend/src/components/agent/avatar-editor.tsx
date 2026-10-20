"use client";

import { useRef, type KeyboardEvent } from "react";

import { Segmented } from "@/components/ui/segmented";
import type { AvatarSpec } from "@/lib/api/types";
import { SEAL_EMOJI, SEAL_HUES } from "@/lib/avatar";
import { cn } from "@/lib/utils";

export interface AvatarDraft {
  kind: AvatarSpec["kind"];
  emoji: string;
  hue: number;
}

/** Radio group laid out as a wrapping row; arrow keys move selection like a native radio set. */
function RadioRow<T extends string | number>({
  label,
  value,
  options,
  onChange,
  render,
  optionLabel,
}: {
  label: string;
  value: T;
  options: readonly T[];
  onChange: (value: T) => void;
  render: (option: T, active: boolean) => React.ReactNode;
  optionLabel: (option: T) => string;
}) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const index = Math.max(0, options.indexOf(value));
  const onKey = (event: KeyboardEvent) => {
    const delta =
      event.key === "ArrowRight" || event.key === "ArrowDown"
        ? 1
        : event.key === "ArrowLeft" || event.key === "ArrowUp"
          ? -1
          : 0;
    if (!delta) return;
    event.preventDefault();
    const next = (index + delta + options.length) % options.length;
    onChange(options[next]);
    refs.current[next]?.focus();
  };
  return (
    <div role="radiogroup" aria-label={label} className="flex flex-wrap gap-1.5">
      {options.map((option, i) => {
        const active = i === index;
        return (
          <button
            key={String(option)}
            ref={(el) => {
              refs.current[i] = el;
            }}
            type="button"
            role="radio"
            aria-checked={active}
            aria-label={optionLabel(option)}
            tabIndex={active ? 0 : -1}
            onClick={() => onChange(option)}
            onKeyDown={onKey}
            className="rounded-lg outline-offset-2"
          >
            {render(option, active)}
          </button>
        );
      })}
    </div>
  );
}

export function AvatarEditor({ value, onChange }: { value: AvatarDraft; onChange: (value: AvatarDraft) => void }) {
  return (
    <div className="flex flex-col gap-4">
      <Segmented<AvatarSpec["kind"]>
        label="Insignia style"
        value={value.kind}
        onChange={(kind) => onChange({ ...value, kind })}
        className="self-start"
        options={[
          { value: "monogram", label: "Monogram" },
          { value: "emoji", label: "Emblem" },
        ]}
      />
      {value.kind === "emoji" && (
        <RadioRow
          label="Emblem"
          value={value.emoji}
          options={SEAL_EMOJI}
          onChange={(emoji) => onChange({ ...value, emoji })}
          optionLabel={(e) => `Emblem ${e}`}
          render={(emoji, active) => (
            <span
              className={cn(
                "grid size-9 place-items-center rounded-lg border text-lg transition-colors",
                active ? "border-signal bg-accent" : "bg-card hover:bg-muted",
              )}
            >
              {emoji}
            </span>
          )}
        />
      )}
      <RadioRow
        label="Plate colour"
        value={value.hue}
        options={SEAL_HUES}
        onChange={(hue) => onChange({ ...value, hue })}
        optionLabel={(h) => `Hue ${h}`}
        render={(hue, active) => (
          <span
            className={cn(
              "grid size-7 place-items-center rounded-full ring-offset-2 ring-offset-background transition-shadow",
              active && "ring-2 ring-foreground",
            )}
            style={{ background: `oklch(0.66 0.13 ${hue})` }}
          />
        )}
      />
    </div>
  );
}
