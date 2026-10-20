"use client";

import { FileText, LoaderCircle, PackageOpen, TriangleAlert, X } from "lucide-react";
import { useState } from "react";

import { Field } from "@/components/form/field";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { usePreviewImport } from "@/lib/api/queries";
import type { Seed } from "@/lib/api/types";
import { pluralize } from "@/lib/format";

/**
 * Upload an existing persona and SKILL.md files. The server parses and repairs them; the owner
 * sees every repair before commissioning. The education then refines them with cited research.
 */
export function BringYourOwn({ seed, onChange }: { seed: Seed | null; onChange: (seed: Seed | null) => void }) {
  const preview = usePreviewImport();
  const [persona, setPersona] = useState<File | null>(null);
  const [skills, setSkills] = useState<File[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [inputKey, setInputKey] = useState(0);

  const analyse = () => {
    setError(null);
    preview.mutate(
      { persona, skills },
      {
        onSuccess: (result) => onChange(result),
        onError: (e) => {
          onChange(null);
          setError(e.message);
        },
      },
    );
  };

  const clear = () => {
    setPersona(null);
    setSkills([]);
    setError(null);
    setInputKey((k) => k + 1);
    onChange(null);
  };

  if (seed) {
    const warnings = seed.skills?.flatMap((s) => (s.warnings ?? []).map((w) => `${s.name}: ${w}`)) ?? [];
    return (
      <div className="rounded-xl border bg-card p-4">
        <div className="mb-3 flex items-start justify-between gap-3">
          <p className="text-sm">
            The education will start from your material and refine it with cited research. Your originals stay as
            version 1.
          </p>
          <Button variant="ghost" size="sm" onClick={clear}>
            <X data-icon="inline-start" /> Remove
          </Button>
        </div>
        <ul className="flex flex-col gap-2 text-sm">
          {seed.persona && (
            <li className="flex items-center gap-2">
              <FileText className="size-4 text-signal-ink" aria-hidden />
              <span className="font-medium">Persona</span>
              <span className="truncate font-mono text-xs text-muted-foreground">{seed.persona.filename}</span>
              <span className="ml-auto text-xs text-muted-foreground">
                {seed.persona.text.length.toLocaleString()} chars
              </span>
            </li>
          )}
          {(seed.skills ?? []).map((s) => (
            <li key={s.name} className="flex items-center gap-2">
              <PackageOpen className="size-4 text-signal-ink" aria-hidden />
              <span className="font-mono text-xs">{s.name}/</span>
              <span className="truncate text-xs text-muted-foreground">{s.description}</span>
              {Object.keys(s.extra_files ?? {}).length > 0 && (
                <span className="ml-auto shrink-0 text-xs text-muted-foreground">
                  +{pluralize(Object.keys(s.extra_files ?? {}).length, "file")}
                </span>
              )}
            </li>
          ))}
        </ul>
        {warnings.length > 0 && (
          <div className="tint-unverifiable mt-3 rounded-lg px-3 py-2 text-xs">
            <p className="mb-1 flex items-center gap-1.5 font-medium">
              <TriangleAlert className="size-3.5" aria-hidden /> Repaired to meet the Agent Skills format
            </p>
            <ul className="flex list-disc flex-col gap-0.5 pl-5">
              {warnings.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          </div>
        )}
      </div>
    );
  }

  return (
    <div key={inputKey} className="flex flex-col gap-4">
      <Field label="Persona file" hint="persona.json from Agent Factory, or any .md / .txt / .json prompt." optional>
        {(ids) => (
          <Input
            {...ids}
            type="file"
            accept=".json,.md,.txt,application/json,text/markdown,text/plain"
            onChange={(e) => setPersona(e.target.files?.[0] ?? null)}
          />
        )}
      </Field>
      <Field
        label="Skills"
        hint="SKILL.md files, or .zip archives of skill folders (from Claude, Agent Factory or any Agent Skills tool)."
        optional
      >
        {(ids) => (
          <Input
            {...ids}
            type="file"
            multiple
            accept=".md,.zip,text/markdown,application/zip"
            onChange={(e) => setSkills(Array.from(e.target.files ?? []))}
          />
        )}
      </Field>
      {error && (
        <p role="alert" className="tint-contradicted rounded-lg px-3 py-2 text-sm">
          {error}
        </p>
      )}
      <div>
        <Button
          type="button"
          variant="outline"
          onClick={analyse}
          disabled={(!persona && skills.length === 0) || preview.isPending}
        >
          {preview.isPending ? <LoaderCircle className="animate-spin" /> : <PackageOpen data-icon="inline-start" />}
          Analyse files
        </Button>
      </div>
    </div>
  );
}
