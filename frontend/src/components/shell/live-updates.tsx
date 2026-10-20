"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useCallback } from "react";
import { toast } from "sonner";

import { useEventStream } from "@/hooks/use-event-stream";
import { keys } from "@/lib/api/queries";
import type { StreamEvent } from "@/lib/events";

/**
 * One app-wide subscription to the global event stream. It keeps the gallery, roster and
 * approvals badge current and raises the toasts that matter wherever you are in the console.
 */
export function LiveUpdates() {
  const qc = useQueryClient();
  const router = useRouter();

  const onEvent = useCallback(
    (event: StreamEvent) => {
      const agentId = event.agent_id;
      switch (event.type) {
        case "agent.status":
        case "research.knowledge_built":
        case "persona.updated":
        case "guardrails.updated":
          void qc.invalidateQueries({ queryKey: keys.agents });
          if (agentId) void qc.invalidateQueries({ queryKey: keys.agent(agentId) });
          break;
        case "agent.ready": {
          void qc.invalidateQueries({ queryKey: keys.agents });
          if (agentId) {
            void qc.invalidateQueries({ queryKey: ["agents", agentId] });
            const onEducationPage = window.location.pathname === `/agents/${agentId}/education`;
            if (!onEducationPage) {
              toast.success(String(event.payload.message ?? "An agent is ready for duty."), {
                action: { label: "Open", onClick: () => router.push(`/agents/${agentId}`) },
              });
            }
          }
          break;
        }
        case "study.completed":
          if (agentId) void qc.invalidateQueries({ queryKey: ["agents", agentId] });
          void qc.invalidateQueries({ queryKey: keys.agents });
          toast(String(event.payload.message || "Study session complete."), {
            description: "A new persona version was published.",
          });
          break;
        case "skills.started":
          if (agentId) void qc.invalidateQueries({ queryKey: keys.skills(agentId) });
          break;
        case "skills.generated": {
          void qc.invalidateQueries({ queryKey: ["skills"] });
          if (agentId) void qc.invalidateQueries({ queryKey: keys.skills(agentId) });
          const count = Number(event.payload.count ?? 0);
          toast.success(count === 1 ? "1 skill is ready" : `${count} skills are ready`, {
            description: "Download them for Claude or any SKILL.md-compatible tool.",
            action: agentId ? { label: "Open", onClick: () => router.push(`/agents/${agentId}/skills`) } : undefined,
          });
          break;
        }
        case "skills.failed":
          if (agentId) void qc.invalidateQueries({ queryKey: keys.skills(agentId) });
          toast.error("Skill generation failed", { description: String(event.payload.error ?? "") });
          break;
        case "task.approval_required":
          void qc.invalidateQueries({ queryKey: ["approvals"] });
          void qc.invalidateQueries({ queryKey: keys.agents });
          if (!window.location.pathname.startsWith("/approvals")) {
            toast.warning("Approval needed", {
              description: String(event.payload.preview ?? ""),
              action: { label: "Review", onClick: () => router.push("/approvals") },
            });
          }
          break;
        case "budget.exceeded":
          toast.error("Run stopped: budget reached", { description: String(event.payload.error ?? "") });
          break;
        case "research.failed":
        case "task.failed":
          void qc.invalidateQueries({ queryKey: keys.agents });
          break;
        default:
          break;
      }
    },
    [qc, router],
  );

  useEventStream("/api/events", onEvent);
  return null;
}
