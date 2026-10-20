"use client";

import { BookOpen, Brain, Plus, Shield, UserRound } from "lucide-react";
import { useRouter } from "next/navigation";

import { AgentSeal } from "@/components/agent/agent-seal";
import { NAV } from "@/components/shell/nav";
import {
  Command,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandSeparator,
} from "@/components/ui/command";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { useAgents } from "@/lib/api/queries";
import { setThemePreference } from "@/lib/theme";

const AGENT_PAGES = [
  { suffix: "", label: "Workspace", icon: UserRound },
  { suffix: "/education", label: "Education", icon: Brain },
  { suffix: "/persona", label: "Persona", icon: UserRound },
  { suffix: "/guardrails", label: "Guardrails", icon: Shield },
  { suffix: "/knowledge", label: "Knowledge", icon: BookOpen },
];

export function CommandPalette({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const router = useRouter();
  const agents = useAgents();
  const go = (href: string) => {
    onOpenChange(false);
    router.push(href);
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        className="top-[22%] translate-y-0 overflow-hidden rounded-xl p-0 sm:max-w-xl"
        showCloseButton={false}
      >
        <DialogTitle className="sr-only">Jump to</DialogTitle>
        <DialogDescription className="sr-only">Search screens, agents and actions</DialogDescription>
        <Command className="rounded-xl">
          <CommandInput placeholder="Search agents, screens, actions…" />
          <CommandList>
            <CommandEmpty>Nothing matches.</CommandEmpty>
            <CommandGroup heading="Go to">
              <CommandItem onSelect={() => go("/agents/new")}>
                <Plus /> Create a new agent
              </CommandItem>
              {NAV.map(({ href, label, icon: Icon }) => (
                <CommandItem key={href} onSelect={() => go(href)}>
                  <Icon /> {label}
                </CommandItem>
              ))}
            </CommandGroup>
            {agents.data && agents.data.length > 0 && (
              <>
                <CommandSeparator />
                <CommandGroup heading="Agents">
                  {agents.data.flatMap((agent) =>
                    AGENT_PAGES.map(({ suffix, label }) => (
                      <CommandItem
                        key={agent.id + suffix}
                        value={`${agent.name} ${label} ${agent.role_title}`}
                        onSelect={() => go(`/agents/${agent.id}${suffix}`)}
                      >
                        <AgentSeal avatar={agent.avatar} name={agent.name} size="sm" className="!size-5" />
                        <span>{agent.name}</span>
                        <span className="text-muted-foreground">— {label}</span>
                      </CommandItem>
                    )),
                  )}
                </CommandGroup>
              </>
            )}
            <CommandSeparator />
            <CommandGroup heading="Theme">
              {(["light", "dark", "system"] as const).map((pref) => (
                <CommandItem
                  key={pref}
                  value={`theme ${pref}`}
                  onSelect={() => {
                    setThemePreference(pref);
                    onOpenChange(false);
                  }}
                >
                  Use {pref === "system" ? "system" : pref} theme
                </CommandItem>
              ))}
            </CommandGroup>
          </CommandList>
        </Command>
      </DialogContent>
    </Dialog>
  );
}
