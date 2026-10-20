import type { AgentSummary, AvatarSpec } from "@/lib/api/types";

/** Seal plate hues offered in the editor (OKLCH hue angles), spaced to stay distinct in both themes. */
export const SEAL_HUES = [24, 52, 88, 145, 172, 210, 250, 285, 320, 355] as const;

export const SEAL_EMOJI = ["📒", "🧾", "🧰", "🛡️", "🔬", "📐", "🧭", "🩺", "🍳", "🌱", "⚖️", "🛠️"] as const;

/** Same rule as backend `default_avatar`: "Agent B" → "B", "Ada Lovelace" → "AL". */
export function monogramFor(name: string): string {
  const words = name.replace(/-/g, " ").split(/\s+/).filter(Boolean);
  const monogram =
    words.length >= 2 && words[0].toLowerCase() === "agent"
      ? words[1].slice(0, 2)
      : words
          .slice(0, 2)
          .map((w) => w[0])
          .join("");
  return (monogram || "A").toUpperCase().slice(0, 2);
}

/** First free "Agent X" name, following the A–Z convention. */
export function suggestAgentName(agents: AgentSummary[] | undefined): string {
  const taken = new Set((agents ?? []).map((a) => a.name.trim().toLowerCase()));
  for (let code = 65; code <= 90; code += 1) {
    const candidate = `Agent ${String.fromCharCode(code)}`;
    if (!taken.has(candidate.toLowerCase())) return candidate;
  }
  return `Agent ${(agents?.length ?? 0) + 1}`;
}

export function hueFor(seed: string): number {
  let hash = 0;
  for (const char of seed) hash = (hash * 31 + char.charCodeAt(0)) >>> 0;
  return SEAL_HUES[hash % SEAL_HUES.length];
}

export function avatarFor(name: string, kind: AvatarSpec["kind"], emoji: string, hue: number): AvatarSpec {
  return kind === "emoji" ? { kind, value: emoji, hue } : { kind: "monogram", value: monogramFor(name), hue };
}
