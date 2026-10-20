"use client";

import { Download, EllipsisVertical, Pause, Play, Trash2 } from "lucide-react";
import { motion } from "motion/react";
import Link from "next/link";
import { useParams, usePathname, useRouter } from "next/navigation";
import { type ReactNode, useState } from "react";
import { toast } from "sonner";

import { AgentSeal } from "@/components/agent/agent-seal";
import { StatusBadge } from "@/components/agent/status-badge";
import { StudyDialog } from "@/components/agent/study-dialog";
import { Notice } from "@/components/page/page";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError } from "@/lib/api/client";
import { useAgent, useDeleteAgent, usePauseResume } from "@/lib/api/queries";
import { AUTONOMY } from "@/lib/domain";
import { cn } from "@/lib/utils";

const TABS = [
  { suffix: "", label: "Workspace" },
  { suffix: "/education", label: "Education" },
  { suffix: "/persona", label: "Persona" },
  { suffix: "/skills", label: "Skills" },
  { suffix: "/guardrails", label: "Guardrails" },
  { suffix: "/knowledge", label: "Knowledge" },
];

export function useAgentId(): string {
  const params = useParams<{ agentId: string }>();
  return params.agentId;
}

export function AgentFrame({ children }: { children: ReactNode }) {
  const agentId = useAgentId();
  const pathname = usePathname();
  const router = useRouter();
  const agent = useAgent(agentId);
  const pauseResume = usePauseResume(agentId);
  const remove = useDeleteAgent();
  const [confirmDelete, setConfirmDelete] = useState(false);
  const base = `/agents/${agentId}`;

  if (agent.error instanceof ApiError && agent.error.status === 404) {
    return (
      <div className="mx-auto max-w-xl px-6 py-24">
        <Notice
          title="Agent not found"
          action={
            <Button asChild>
              <Link href="/">Back to agents</Link>
            </Button>
          }
        >
          It may have been deleted.
        </Notice>
      </div>
    );
  }

  const a = agent.data;
  const ready = Boolean(a && a.persona_version > 0);

  return (
    <div className="flex min-h-full flex-col">
      <div className="border-b bg-sunken/40">
        <div className="mx-auto w-full max-w-[1440px] px-4 pt-6 sm:px-6 lg:px-10 lg:pt-8">
          <div className="flex flex-col gap-5 md:flex-row md:items-center md:justify-between">
            <div className="flex min-w-0 items-center gap-4">
              {a ? (
                <AgentSeal avatar={a.avatar} name={a.name} size="lg" turning={a.status === "studying"} />
              ) : (
                <Skeleton className="size-16 rounded-full" />
              )}
              <div className="min-w-0">
                {a ? (
                  <>
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                      <h1 className="display truncate text-3xl font-medium">{a.name}</h1>
                      <StatusBadge status={a.status} />
                    </div>
                    <p className="mt-1 truncate text-sm text-muted-foreground">
                      {a.role_title || "Researching its role"} · {AUTONOMY[a.autonomy_level].label}
                      {a.persona_version > 0 && <span className="font-mono"> · persona v{a.persona_version}</span>}
                    </p>
                  </>
                ) : (
                  <>
                    <Skeleton className="h-8 w-48" />
                    <Skeleton className="mt-2 h-4 w-64" />
                  </>
                )}
              </div>
            </div>

            {a && (
              <div className="flex flex-wrap items-center gap-2">
                <StudyDialog agentId={agentId} agentName={a.name} disabled={!ready || a.status === "studying"} />
                <Button
                  variant="outline"
                  onClick={() => pauseResume.mutate(!a.paused)}
                  disabled={pauseResume.isPending}
                  aria-pressed={a.paused}
                  className={cn(a.paused && "border-signal")}
                >
                  {a.paused ? <Play data-icon="inline-start" /> : <Pause data-icon="inline-start" />}
                  {a.paused ? "Resume" : "Pause"}
                </Button>
                <Button
                  asChild
                  variant="outline"
                  aria-disabled={!ready}
                  className={cn(!ready && "pointer-events-none opacity-50")}
                >
                  <a href={`/api/agents/${agentId}/export`} download tabIndex={ready ? undefined : -1}>
                    <Download data-icon="inline-start" />
                    Export
                  </a>
                </Button>
                <DropdownMenu>
                  <DropdownMenuTrigger asChild>
                    <Button variant="ghost" size="icon" aria-label="More actions">
                      <EllipsisVertical />
                    </Button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end">
                    <DropdownMenuItem asChild>
                      <Link href={`/activity?agent=${agentId}`}>View audit trail</Link>
                    </DropdownMenuItem>
                    <DropdownMenuSeparator />
                    <DropdownMenuItem variant="destructive" onSelect={() => setConfirmDelete(true)}>
                      <Trash2 /> Delete agent
                    </DropdownMenuItem>
                  </DropdownMenuContent>
                </DropdownMenu>
              </div>
            )}
          </div>

          <nav aria-label="Agent sections" className="-mb-px mt-6 flex gap-1 overflow-x-auto">
            {TABS.map(({ suffix, label }) => {
              const href = base + suffix;
              const active = suffix === "" ? pathname === base : pathname.startsWith(href);
              return (
                <Link
                  key={label}
                  href={href}
                  aria-current={active ? "page" : undefined}
                  className={cn(
                    "relative px-3 pt-1 pb-3 text-sm font-medium whitespace-nowrap transition-colors",
                    active ? "text-foreground" : "text-muted-foreground hover:text-foreground",
                  )}
                >
                  {label}
                  {active && (
                    <motion.span
                      layoutId="agent-tab-underline"
                      className="absolute inset-x-2 bottom-0 h-0.5 rounded-full bg-signal"
                      transition={{ type: "spring", stiffness: 500, damping: 40 }}
                    />
                  )}
                </Link>
              );
            })}
          </nav>
        </div>
      </div>

      <div className="flex-1">{children}</div>

      <AlertDialog open={confirmDelete} onOpenChange={setConfirmDelete}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Delete {a?.name}?</AlertDialogTitle>
            <AlertDialogDescription>
              This removes the agent, its persona versions, knowledge and conversations. Export it first if you may want
              it back. The audit trail is kept.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              onClick={() =>
                remove.mutate(agentId, {
                  onSuccess: () => {
                    toast.success(`${a?.name ?? "Agent"} deleted`);
                    router.replace("/");
                  },
                })
              }
            >
              Delete agent
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
