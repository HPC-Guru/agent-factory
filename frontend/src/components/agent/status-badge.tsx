import { STATUS } from "@/lib/domain";
import type { AgentStatus } from "@/lib/api/types";
import { cn } from "@/lib/utils";

export function StatusDot({ status, className }: { status: AgentStatus; className?: string }) {
  const meta = STATUS[status];
  return (
    <span
      aria-hidden
      className={cn(
        "inline-block size-2 shrink-0 rounded-full",
        meta.dot,
        meta.live && "animate-signal-pulse",
        className,
      )}
    />
  );
}

export function StatusBadge({
  status,
  className,
  size = "md",
}: {
  status: AgentStatus;
  className?: string;
  size?: "sm" | "md";
}) {
  const meta = STATUS[status];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full font-medium whitespace-nowrap",
        size === "sm" ? "px-2 py-0.5 text-[11px]" : "px-2.5 py-1 text-xs",
        meta.tint,
        className,
      )}
    >
      <StatusDot status={status} />
      {meta.label}
    </span>
  );
}
