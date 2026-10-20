"use client";

import { Download, FileCode2, Quote, Workflow } from "lucide-react";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { skillDownloads } from "@/lib/api/queries";
import type { SkillSummary } from "@/lib/api/types";
import { pluralize, timeAgo } from "@/lib/format";
import { cn } from "@/lib/utils";

const ORIGIN = {
  generated: { label: "Generated", tint: "tint-signal", title: "Written from the agent's research" },
  imported: { label: "Imported", tint: "tint-unverifiable", title: "Your original, waiting to be refined" },
  refined: { label: "Refined", tint: "tint-verified", title: "Your skill, refined with cited research" },
} as const;

export function OriginBadge({ origin }: { origin: SkillSummary["origin"] }) {
  const o = ORIGIN[origin];
  return (
    <span title={o.title} className={cn("rounded-full px-2 py-0.5 text-[11px] font-medium", o.tint)}>
      {o.label}
    </span>
  );
}

/** One skill in a grid: what it does, where it came from, and a one-click zip. */
export function SkillCard({ skill, showAgent = false }: { skill: SkillSummary; showAgent?: boolean }) {
  const href = `/agents/${skill.agent_id}/skills/${encodeURIComponent(skill.name)}`;
  return (
    <article className="surface group relative flex flex-col p-5 transition-colors hover:border-signal/50">
      <div className="mb-3 flex items-center gap-2">
        <OriginBadge origin={skill.origin} />
        <span className="font-mono text-[11px] text-muted-foreground">v{skill.version}</span>
        {showAgent && (
          <span className="ml-auto truncate text-xs text-muted-foreground" title={skill.role_title}>
            {skill.agent_name}
          </span>
        )}
      </div>
      <h3 className="text-base leading-snug font-semibold">
        <Link href={href} className="after:absolute after:inset-0 focus-visible:outline-none">
          {skill.title}
        </Link>
      </h3>
      <p className="mt-0.5 font-mono text-xs break-all text-signal-ink">{skill.name}/</p>
      <p className="mt-3 line-clamp-3 text-sm text-muted-foreground">{skill.description}</p>
      <div className="mt-auto flex items-center gap-3 pt-4 text-xs text-muted-foreground">
        <span className="inline-flex items-center gap-1">
          <Workflow className="size-3.5" aria-hidden /> {pluralize(skill.step_count, "step")}
        </span>
        <span className="inline-flex items-center gap-1">
          <Quote className="size-3.5" aria-hidden /> {pluralize(skill.source_count, "source")}
        </span>
        <span className="ml-auto">{timeAgo(skill.updated_at)}</span>
        <Button
          asChild
          variant="ghost"
          size="icon-sm"
          className="relative z-10 -my-1"
          aria-label={`Download ${skill.name}.zip`}
        >
          <a href={skillDownloads.skill(skill.agent_id, skill.name)} download>
            <Download />
          </a>
        </Button>
      </div>
    </article>
  );
}

const GUIDES = [
  {
    id: "claude-ai",
    label: "Claude apps",
    steps: [
      "Download a single skill — its zip has the skill folder at the root, as Claude expects.",
      "In Claude, open Settings › Capabilities and make sure code execution is on.",
      "Upload the zip under Customize › Skills, then switch the skill on.",
    ],
  },
  {
    id: "claude-code",
    label: "Claude Code",
    steps: [
      "Download all skills and unzip.",
      "Copy the folders into ~/.claude/skills/ (just you) or .claude/skills/ in a repository (whole team).",
      "Claude Code finds them automatically and uses each one when its description matches the task.",
    ],
  },
  {
    id: "api",
    label: "Claude API",
    steps: [
      "Upload each skill folder with the Skills API (/v1/skills).",
      "Attach the skill id to requests together with the code execution tool.",
    ],
  },
  {
    id: "other",
    label: "Other LLMs",
    steps: [
      "Tools that read SKILL.md folders (the open Agent Skills format) can use them unchanged.",
      "For any other chat model, paste SKILL.md into its system prompt or custom instructions and attach the files in references/.",
    ],
  },
] as const;

export function InstallGuide({ className }: { className?: string }) {
  return (
    <section className={cn("surface p-5", className)} aria-labelledby="install-heading">
      <h2 id="install-heading" className="mb-1 flex items-center gap-2 text-sm font-semibold">
        <FileCode2 className="size-4 text-signal-ink" aria-hidden /> Install anywhere
      </h2>
      <p className="mb-4 text-sm text-muted-foreground">
        Every skill is a standard SKILL.md folder with cited references.
      </p>
      <Tabs defaultValue="claude-ai">
        <TabsList className="flex-wrap">
          {GUIDES.map((g) => (
            <TabsTrigger key={g.id} value={g.id}>
              {g.label}
            </TabsTrigger>
          ))}
        </TabsList>
        {GUIDES.map((g) => (
          <TabsContent key={g.id} value={g.id} className="mt-3">
            <ol className="flex list-decimal flex-col gap-2 pl-5 text-sm">
              {g.steps.map((step) => (
                <li key={step}>{step}</li>
              ))}
            </ol>
          </TabsContent>
        ))}
      </Tabs>
    </section>
  );
}
