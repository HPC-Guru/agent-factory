/** Word- and list-level diffs for the persona and guardrail version views. */

export interface DiffToken {
  type: "same" | "add" | "del";
  text: string;
}

const MAX_CELLS = 400_000;

function tokenize(text: string): string[] {
  return text.match(/\s+|[^\s]+/g) ?? [];
}

/** Longest-common-subsequence word diff. Falls back to whole replacement for huge inputs. */
export function diffWords(before: string, after: string): DiffToken[] {
  const a = tokenize(before);
  const b = tokenize(after);
  if (a.length * b.length > MAX_CELLS) {
    return [
      ...(before ? [{ type: "del" as const, text: before }] : []),
      ...(after ? [{ type: "add" as const, text: after }] : []),
    ];
  }
  const rows = a.length + 1;
  const cols = b.length + 1;
  const table = new Uint32Array(rows * cols);
  for (let i = a.length - 1; i >= 0; i -= 1) {
    for (let j = b.length - 1; j >= 0; j -= 1) {
      table[i * cols + j] =
        a[i] === b[j]
          ? table[(i + 1) * cols + j + 1] + 1
          : Math.max(table[(i + 1) * cols + j], table[i * cols + j + 1]);
    }
  }
  const out: DiffToken[] = [];
  const push = (type: DiffToken["type"], text: string) => {
    const last = out[out.length - 1];
    if (last && last.type === type) last.text += text;
    else out.push({ type, text });
  };
  let i = 0;
  let j = 0;
  while (i < a.length && j < b.length) {
    if (a[i] === b[j]) {
      push("same", a[i]);
      i += 1;
      j += 1;
    } else if (table[(i + 1) * cols + j] >= table[i * cols + j + 1]) {
      push("del", a[i]);
      i += 1;
    } else {
      push("add", b[j]);
      j += 1;
    }
  }
  while (i < a.length) push("del", a[i++]);
  while (j < b.length) push("add", b[j++]);
  return out;
}

export interface ListDiff {
  removed: string[];
  added: string[];
  kept: string[];
}

export function diffLists(before: string[], after: string[]): ListDiff {
  const b = new Set(before);
  const a = new Set(after);
  return {
    removed: before.filter((x) => !a.has(x)),
    added: after.filter((x) => !b.has(x)),
    kept: after.filter((x) => b.has(x)),
  };
}

/** Render any persona/guardrail field value as display text (or a list of lines). */
export function displayValue(value: unknown): string | string[] {
  if (value === null || value === undefined) return "";
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  if (Array.isArray(value)) {
    return value.map((item) => {
      if (typeof item === "string") return item;
      if (item && typeof item === "object") {
        const record = item as Record<string, unknown>;
        if (typeof record.statement === "string") return record.statement;
        if (typeof record.summary === "string") return `v${String(record.version ?? "")} ${record.summary}`.trim();
        if (typeof record.title === "string") return record.title;
        if (typeof record.description === "string") return record.description;
      }
      return JSON.stringify(item);
    });
  }
  if (typeof value === "object") {
    return Object.entries(value as Record<string, unknown>).map(
      ([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : String(v)}`,
    );
  }
  return String(value);
}

export function humanizeField(field: string): string {
  const label = field.replace(/[._]/g, " ").trim();
  return label.charAt(0).toUpperCase() + label.slice(1);
}
