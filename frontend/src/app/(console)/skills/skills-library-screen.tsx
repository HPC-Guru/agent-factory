"use client";

import { Download, Library, Search } from "lucide-react";
import Link from "next/link";
import { useDeferredValue, useState } from "react";

import { Notice, Page, PageHeader } from "@/components/page/page";
import { InstallGuide, SkillCard } from "@/components/skills/skill-parts";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { skillDownloads, useSkillLibrary } from "@/lib/api/queries";
import { formatInt } from "@/lib/format";

/** Every skill learned by every agent: the company's reusable, owned know-how. */
export function SkillsLibraryScreen() {
  const [query, setQuery] = useState("");
  const deferred = useDeferredValue(query.trim());
  const library = useSkillLibrary(deferred);
  const all = useSkillLibrary("");
  const items = library.data ?? [];
  const everything = all.data ?? [];
  const stats = [
    { label: "Skills", value: everything.length },
    { label: "Agents", value: new Set(everything.map((s) => s.agent_id)).size },
    { label: "Cited sources", value: everything.reduce((n, s) => n + s.source_count, 0) },
    { label: "From your imports", value: everything.filter((s) => s.origin !== "generated").length },
  ];

  return (
    <Page wide>
      <PageHeader
        eyebrow="Intellectual property"
        title="Skills library"
        description="Every skill your agents learned, with provenance and citations. Install them in Claude or any SKILL.md-compatible tool, or keep them as your company’s playbook."
        actions={
          everything.length > 0 && (
            <Button asChild>
              <a href={skillDownloads.library} download>
                <Download data-icon="inline-start" /> Download library
              </a>
            </Button>
          )
        }
      />

      <dl className="surface mb-6 grid grid-cols-2 gap-px overflow-hidden bg-border sm:grid-cols-4">
        {stats.map((s) => (
          <div key={s.label} className="bg-card px-5 py-4">
            <dt className="eyebrow">{s.label}</dt>
            <dd className="display mt-1 text-2xl tabular">{all.data ? formatInt(s.value) : "—"}</dd>
          </div>
        ))}
      </dl>

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
        <div className="min-w-0">
          <div className="relative mb-4">
            <Search
              className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground"
              aria-hidden
            />
            <Input
              type="search"
              aria-label="Search skills"
              placeholder="Search by task, role, agent or skill name"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              className="pl-9"
            />
          </div>
          {!library.data ? (
            <div className="grid gap-4 sm:grid-cols-2">
              <Skeleton className="h-52 rounded-2xl" />
              <Skeleton className="h-52 rounded-2xl" />
            </div>
          ) : items.length === 0 ? (
            <Notice
              icon={<Library className="size-5" />}
              title={deferred ? "No matching skills" : "The library is empty"}
              action={
                deferred ? undefined : (
                  <Button asChild>
                    <Link href="/agents/new">Commission an agent</Link>
                  </Button>
                )
              }
            >
              {deferred
                ? "Try a task or role name."
                : "Skills are written automatically when an agent finishes its education."}
            </Notice>
          ) : (
            <div className="grid gap-4 sm:grid-cols-2">
              {items.map((skill) => (
                <SkillCard key={`${skill.agent_id}/${skill.name}`} skill={skill} showAgent />
              ))}
            </div>
          )}
        </div>
        <InstallGuide className="self-start" />
      </div>
    </Page>
  );
}
