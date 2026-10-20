"use client";

import { Plus, X } from "lucide-react";
import { type KeyboardEvent, useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

/** Editable list of short strings: edit in place, remove, or add with Enter. */
export function ListEditor({
  value,
  onChange,
  label,
  placeholder,
  maxItems = 40,
  mono = false,
}: {
  value: string[];
  onChange: (value: string[]) => void;
  label: string;
  placeholder: string;
  maxItems?: number;
  mono?: boolean;
}) {
  const [draft, setDraft] = useState("");
  const add = () => {
    const item = draft.trim();
    if (!item || value.includes(item) || value.length >= maxItems) return;
    onChange([...value, item]);
    setDraft("");
  };
  const onKey = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Enter") {
      event.preventDefault();
      add();
    }
  };
  return (
    <div className="flex flex-col gap-1.5">
      <ul className="flex flex-col gap-1.5" aria-label={label}>
        {value.map((item, i) => (
          <li key={i} className="group flex items-center gap-1.5">
            <Input
              value={item}
              aria-label={`${label} ${i + 1}`}
              className={mono ? "font-mono text-[13px]" : undefined}
              onChange={(e) => onChange(value.map((v, j) => (j === i ? e.target.value : v)))}
              onBlur={() => {
                if (!item.trim()) onChange(value.filter((_, j) => j !== i));
              }}
            />
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              aria-label={`Remove ${item || "item"}`}
              onClick={() => onChange(value.filter((_, j) => j !== i))}
            >
              <X />
            </Button>
          </li>
        ))}
      </ul>
      <div className="flex items-center gap-1.5">
        <Input
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={onKey}
          placeholder={placeholder}
          aria-label={`Add to ${label}`}
          className={mono ? "font-mono text-[13px]" : undefined}
        />
        <Button
          type="button"
          variant="outline"
          size="icon-sm"
          aria-label={`Add to ${label}`}
          onClick={add}
          disabled={!draft.trim()}
        >
          <Plus />
        </Button>
      </div>
    </div>
  );
}
