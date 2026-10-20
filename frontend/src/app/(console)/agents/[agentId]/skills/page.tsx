"use client";

import { Download, LoaderCircle, Puzzle, Sparkles } from "lucide-react";
import { useCallback, useState } from "react";
import { toast } from "sonner";

import { useAgentId } from "@/components/agent/agent-frame";
import { Notice, Page } from "@/components/page/page";
import { InstallGuide, SkillCard } from "@/components/skills/skill-parts";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useEventStream } from "@/hooks/use-event-stream";
import { skillDownloads, useAgent, useAgentSkills, useGenerateSkills } from "@/lib/api/queries";
import type { StreamEvent } from "@/lib/events";

export default function SkillsPage() {
  const agentId = useAgentId();
  const agent = useAgent(agentId);
  const skills = useAgentSkills(agentId);
  const generate = useGenerateSkills(agentId);
  const [working, setWorking] = useState(false);
  const [notes, setNotes] = useState<string[]>([]);

  const onEvent = useCallback((event: StreamEvent) => {
    if (event.type === "skills.started") setWorking(true);
    if (event.type === "skills.generated") {
      setWorking(false);
      setNotes(Array.isArray(event.payload.notes) ? (event.payload.notes as string[]) : []);
    }
    if (event.type === "skills.failed") setWorking(false);
  }, []);
  useEventStream(`/api/agents/${agentId}/events`, onEvent);

  const educated = (agent.data?.persona_version ?? 0) > 0;
  const list = skills.data ?? [];
  const hasImports = list.some((s) => s.origin === "imported");
  const busy = working || generate.isPending;

  const run = () =>
    generate.mutate(undefined, {
      onSuccess: (r) => {
        setWorking(true);
        toast(r.message);
      },
    });

  return (
    <Page wide>
      <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="display text-2xl font-medium">Skills</h2>
          <p className="max-w-2xl text-sm text-muted-foreground">
            Each core task of the job, packaged as an Agent Skill (SKILL.md) grounded in what the agent researched —
            ready for Claude, Claude Code, the Claude API and other LLM tools.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {list.length > 0 && (
            <Button asChild variant="outline">
              <a href={skillDownloads.agent(agentId)} download>
                <Download data-icon="inline-start" /> Download all
              </a>
            </Button>
          )}
          <Button onClick={run} disabled={!educated || busy}>
            {busy ? <LoaderCircle className="animate-spin" /> : <Sparkles data-icon="inline-start" />}
            {busy
              ? "Writing skills…"
              : hasImports
                ? "Refine my skills"
                : list.length
                  ? "Regenerate"
                  : "Generate skills"}
          </Button>
        </div>
      </div>

      {busy && (
        <p role="status" className="tint-studying mb-5 rounded-lg px-3 py-2 text-sm">
          Turning each task into a skill using the agent’s cited knowledge. Existing skills get a new version; nothing
          is overwritten.
        </p>
      )}
      {hasImports && !busy && (
        <p className="tint-unverifiable mb-5 rounded-lg px-3 py-2 text-sm">
          Your imported skills are refined with this agent’s research when skills are generated. Each original stays as
          version 1, so you can compare what changed.
        </p>
      )}
      {notes.length > 0 && (
        <ul className="tint-muted mb-5 flex flex-col gap-1 rounded-lg px-3 py-2 text-sm">
          {notes.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
      )}

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
        <div className="min-w-0">
          {!skills.data ? (
            <div className="grid gap-4 sm:grid-cols-2">
              <Skeleton className="h-52 rounded-2xl" />
              <Skeleton className="h-52 rounded-2xl" />
            </div>
          ) : list.length === 0 ? (
            <Notice
              icon={<Puzzle className="size-5" />}
              title={educated ? "No skills yet" : "Skills come after education"}
              action={
                educated ? (
                  <Button onClick={run} disabled={busy}>
                    <Sparkles data-icon="inline-start" /> Generate skills
                  </Button>
                ) : undefined
              }
            >
              {educated
                ? "Turn this agent’s core tasks into portable skills your team can install in any assistant."
                : "Once the agent finishes its education, its core tasks are turned into skills automatically."}
            </Notice>
          ) : (
            <div className="grid gap-4 sm:grid-cols-2">
              {list.map((skill) => (
                <SkillCard key={skill.name} skill={skill} />
              ))}
            </div>
          )}
        </div>
        <InstallGuide className="self-start" />
      </div>
    </Page>
  );
}
