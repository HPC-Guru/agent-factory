"use client";

import { LogOut, Plus, Search } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";

import { AgentSeal } from "@/components/agent/agent-seal";
import { StatusDot } from "@/components/agent/status-badge";
import { Brand } from "@/components/shell/brand";
import { NAV } from "@/components/shell/nav";
import { ThemeSwitch } from "@/components/shell/theme-switch";
import { Button } from "@/components/ui/button";
import { useAgents, useApprovals, useAuthState, useLogout } from "@/lib/api/queries";
import { cn } from "@/lib/utils";

export function Sidebar({ onNavigate, onOpenPalette }: { onNavigate?: () => void; onOpenPalette: () => void }) {
  const pathname = usePathname();
  const router = useRouter();
  const agents = useAgents();
  const approvals = useApprovals("pending");
  const auth = useAuthState();
  const logout = useLogout();
  const pending = approvals.data?.length ?? 0;

  return (
    <div className="flex h-full flex-col gap-6 px-4 py-5">
      <div className="flex items-center justify-between px-1">
        <Brand />
      </div>

      <button
        type="button"
        onClick={onOpenPalette}
        className="flex h-9 items-center gap-2 rounded-lg border bg-sunken px-3 text-sm text-muted-foreground transition-colors hover:text-foreground"
      >
        <Search className="size-4" aria-hidden />
        <span>Jump to…</span>
        <kbd className="ml-auto rounded border bg-background px-1.5 font-mono text-[10px] tracking-wide">⌘K</kbd>
      </button>

      <nav aria-label="Primary" className="flex flex-col gap-0.5">
        {NAV.map(({ href, label, icon: Icon, match }) => {
          const active = match(pathname);
          return (
            <Link
              key={href}
              href={href}
              onClick={onNavigate}
              aria-current={active ? "page" : undefined}
              className={cn(
                "group relative flex h-9 items-center gap-3 rounded-lg px-3 text-sm font-medium transition-colors",
                active
                  ? "bg-raised text-foreground shadow-sm ring-1 ring-border"
                  : "text-muted-foreground hover:bg-muted hover:text-foreground",
              )}
            >
              {active && <span aria-hidden className="absolute inset-y-2 left-0 w-0.5 rounded-full bg-signal" />}
              <Icon className="size-4" aria-hidden />
              {label}
              {href === "/approvals" && pending > 0 && (
                <span className="ml-auto rounded-full bg-unverifiable px-1.5 font-mono text-[10px] font-semibold leading-[18px] text-background tabular">
                  {pending}
                </span>
              )}
            </Link>
          );
        })}
      </nav>

      <section aria-labelledby="roster-heading" className="flex min-h-0 flex-1 flex-col gap-2">
        <div className="flex items-center justify-between px-1">
          <h2 id="roster-heading" className="eyebrow">
            Roster
          </h2>
          <Button
            variant="ghost"
            size="icon-xs"
            aria-label="Create agent"
            onClick={() => {
              onNavigate?.();
              router.push("/agents/new");
            }}
          >
            <Plus />
          </Button>
        </div>
        <ul className="-mx-1 flex min-h-0 flex-col gap-0.5 overflow-y-auto px-1 pb-1">
          {agents.data?.map((agent) => {
            const href = `/agents/${agent.id}`;
            const active = pathname.startsWith(href);
            return (
              <li key={agent.id}>
                <Link
                  href={href}
                  onClick={onNavigate}
                  aria-current={active ? "page" : undefined}
                  className={cn(
                    "flex items-center gap-2.5 rounded-lg px-2 py-1.5 text-sm transition-colors",
                    active
                      ? "bg-muted text-foreground"
                      : "text-muted-foreground hover:bg-muted/70 hover:text-foreground",
                  )}
                >
                  <AgentSeal avatar={agent.avatar} name={agent.name} size="sm" turning={agent.status === "studying"} />
                  <span className="min-w-0 flex-1 truncate">{agent.name}</span>
                  <StatusDot status={agent.status} />
                </Link>
              </li>
            );
          })}
          {agents.data?.length === 0 && <li className="px-2 py-1.5 text-sm text-muted-foreground">No agents yet.</li>}
        </ul>
      </section>

      <div className="flex items-center gap-2 border-t pt-4">
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium">{auth.data?.user?.display_name ?? "—"}</p>
          <p className="truncate text-xs text-muted-foreground">{auth.data?.user?.email}</p>
        </div>
        <ThemeSwitch />
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label="Sign out"
          title="Sign out"
          onClick={() =>
            logout.mutate(undefined, {
              onSuccess: () => router.replace("/login"),
            })
          }
        >
          <LogOut />
        </Button>
      </div>
    </div>
  );
}
