import { useId } from "react";

import type { AvatarSpec } from "@/lib/api/types";
import { cn } from "@/lib/utils";

const SIZES = {
  sm: { box: 32, text: "text-[12px]" },
  md: { box: 44, text: "text-base" },
  lg: { box: 64, text: "text-xl" },
  xl: { box: 120, text: "text-[2.6rem]" },
} as const;

/** Laser nodes on the outer thread ring (degrees), echoing the kit's glowing endpoints. */
const NODES = [-62, 28, 118, 208];

/**
 * The agent's insignia in the Precision Matrix language: fine metallic threads (platinum → violet →
 * ice) around a core tinted with the agent's own hue, with glowing laser nodes on the ring. The
 * ring turns slowly while the agent is studying.
 */
export function AgentSeal({
  avatar,
  name,
  size = "md",
  turning = false,
  className,
}: {
  avatar: AvatarSpec;
  name: string;
  size?: keyof typeof SIZES;
  turning?: boolean;
  className?: string;
}) {
  const { box, text } = SIZES[size];
  const hue = avatar.hue ?? 270;
  const uid = useId().replace(/[^a-zA-Z0-9]/g, "");
  const thread = `thread-${uid}`;
  return (
    <span
      role="img"
      aria-label={`${name} insignia`}
      className={cn("relative inline-grid shrink-0 place-items-center", className)}
      style={{ width: box, height: box, ["--seal-hue" as string]: hue }}
    >
      <svg viewBox="0 0 100 100" aria-hidden className="absolute inset-0 size-full overflow-visible">
        <defs>
          <linearGradient id={thread} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" style={{ stopColor: "var(--brand-a)" }} />
            <stop offset="55%" style={{ stopColor: "var(--brand-b)" }} />
            <stop offset="100%" style={{ stopColor: "var(--brand-c)" }} />
          </linearGradient>
        </defs>
        <circle cx="50" cy="50" r="36" fill="oklch(0.6 0.13 var(--seal-hue) / 0.16)" />
        <circle
          cx="50"
          cy="50"
          r="36"
          fill="none"
          stroke="oklch(0.62 0.13 var(--seal-hue))"
          strokeOpacity="0.55"
          strokeWidth="1"
        />
        <g
          className={cn("origin-center", turning && "animate-[spin_18s_linear_infinite]")}
          style={{ transformBox: "view-box" }}
        >
          {[44, 47.5].map((r, i) => (
            <circle
              key={r}
              cx="50"
              cy="50"
              r={r}
              fill="none"
              stroke={`url(#${thread})`}
              strokeWidth={i === 0 ? 1.1 : 0.6}
              strokeOpacity={i === 0 ? 0.9 : 0.5}
              strokeDasharray={i === 0 ? undefined : "18 6 3 6"}
            />
          ))}
          {NODES.map((deg, i) => {
            const rad = (deg * Math.PI) / 180;
            const cx = 50 + 44 * Math.cos(rad);
            const cy = 50 + 44 * Math.sin(rad);
            const color = i % 2 === 0 ? "var(--signal)" : "var(--ice)";
            return (
              <g key={deg}>
                <circle cx={cx} cy={cy} r="4.2" fill={color} opacity="0.28" />
                <circle cx={cx} cy={cy} r="2" fill={color} />
              </g>
            );
          })}
        </g>
      </svg>
      <span
        className={cn(
          "relative leading-none select-none",
          avatar.kind === "emoji" ? text : cn("wordmark !tracking-[0.02em] text-foreground", text),
        )}
      >
        {avatar.value}
      </span>
    </span>
  );
}
