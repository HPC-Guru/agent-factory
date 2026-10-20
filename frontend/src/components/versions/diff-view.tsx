import type { FieldChange } from "@/lib/api/types";
import { diffLists, diffWords, displayValue, humanizeField } from "@/lib/diff";
import { cn } from "@/lib/utils";

function TextDiff({ before, after }: { before: string; after: string }) {
  const tokens = diffWords(before, after);
  return (
    <div className="grid gap-3 md:grid-cols-2">
      <div className="rounded-lg border bg-sunken/50 p-3 text-sm leading-relaxed whitespace-pre-wrap">
        <p className="eyebrow mb-2">Before</p>
        {tokens
          .filter((t) => t.type !== "add")
          .map((t, i) =>
            t.type === "del" ? (
              <del
                key={i}
                className="rounded-sm bg-[color-mix(in_oklch,var(--contradicted)_18%,transparent)] text-contradicted decoration-contradicted/60"
              >
                {t.text}
              </del>
            ) : (
              <span key={i}>{t.text}</span>
            ),
          )}
      </div>
      <div className="rounded-lg border bg-card p-3 text-sm leading-relaxed whitespace-pre-wrap">
        <p className="eyebrow mb-2">After</p>
        {tokens
          .filter((t) => t.type !== "del")
          .map((t, i) =>
            t.type === "add" ? (
              <ins
                key={i}
                className="rounded-sm bg-[color-mix(in_oklch,var(--verified)_18%,transparent)] text-verified no-underline"
              >
                {t.text}
              </ins>
            ) : (
              <span key={i}>{t.text}</span>
            ),
          )}
      </div>
    </div>
  );
}

function ListDiffView({ before, after }: { before: string[]; after: string[] }) {
  const d = diffLists(before, after);
  return (
    <div className="grid gap-3 md:grid-cols-2">
      <ul className="flex flex-col gap-1 rounded-lg border bg-sunken/50 p-3 text-sm">
        <li className="eyebrow mb-1">Before</li>
        {before.length === 0 && <li className="text-muted-foreground">—</li>}
        {before.map((item, i) => (
          <li key={i} className={cn(d.removed.includes(item) && "tint-contradicted -mx-1 rounded px-1 line-through")}>
            {item}
          </li>
        ))}
      </ul>
      <ul className="flex flex-col gap-1 rounded-lg border bg-card p-3 text-sm">
        <li className="eyebrow mb-1">After</li>
        {after.length === 0 && <li className="text-muted-foreground">—</li>}
        {after.map((item, i) => (
          <li key={i} className={cn(d.added.includes(item) && "tint-verified -mx-1 rounded px-1")}>
            {item}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Side-by-side field diff between two versions. */
export function DiffView({ changes }: { changes: FieldChange[] }) {
  if (changes.length === 0) {
    return (
      <p className="rounded-lg border border-dashed p-6 text-center text-sm text-muted-foreground">
        These versions are identical.
      </p>
    );
  }
  return (
    <div className="flex flex-col gap-6">
      {changes.map((change) => {
        const before = displayValue(change.before);
        const after = displayValue(change.after);
        return (
          <section key={change.field} aria-label={`Changes to ${humanizeField(change.field)}`}>
            <h3 className="mb-2 font-mono text-xs font-medium tracking-wide text-muted-foreground uppercase">
              {humanizeField(change.field)}
            </h3>
            {Array.isArray(before) || Array.isArray(after) ? (
              <ListDiffView
                before={Array.isArray(before) ? before : before ? [before] : []}
                after={Array.isArray(after) ? after : after ? [after] : []}
              />
            ) : (
              <TextDiff before={before} after={after} />
            )}
          </section>
        );
      })}
    </div>
  );
}

/** Client-side field diff for documents without a server diff endpoint (guardrails). */
export function diffObjects(
  before: Record<string, unknown>,
  after: Record<string, unknown>,
  prefix = "",
): FieldChange[] {
  const fields = new Set([...Object.keys(before), ...Object.keys(after)]);
  const changes: FieldChange[] = [];
  for (const field of fields) {
    const a = before[field];
    const b = after[field];
    const isObject = (v: unknown) => v !== null && typeof v === "object" && !Array.isArray(v);
    if (isObject(a) && isObject(b)) {
      changes.push(...diffObjects(a as Record<string, unknown>, b as Record<string, unknown>, `${prefix}${field}.`));
    } else if (JSON.stringify(a) !== JSON.stringify(b)) {
      changes.push({ field: prefix + field, before: a, after: b });
    }
  }
  return changes;
}
