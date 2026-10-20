"use client";

import { ExternalLink, LoaderCircle, Save, Trash2, Undo2 } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { type ReactNode, useMemo, useState } from "react";
import { toast } from "sonner";

import { useAgentId } from "@/components/agent/agent-frame";
import { AgentSeal } from "@/components/agent/agent-seal";
import { AvatarEditor, type AvatarDraft } from "@/components/agent/avatar-editor";
import { Field } from "@/components/form/field";
import { ListEditor } from "@/components/form/list-editor";
import { Page } from "@/components/page/page";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Segmented } from "@/components/ui/segmented";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { DiffView } from "@/components/versions/diff-view";
import { VersionHistory } from "@/components/versions/version-history";
import {
  usePersona,
  usePersonaDiff,
  usePersonaVersions,
  useRollbackPersona,
  useUpdatePersona,
} from "@/lib/api/queries";
import type { Citation, PersonaContent, PersonaVersion, QualityStandard } from "@/lib/api/types";
import { avatarFor } from "@/lib/avatar";
import { GAP_REASONS } from "@/components/education/research-feed";
import { formatDateTime, hostOf } from "@/lib/format";
import { ease } from "@/lib/motion";
import { cn } from "@/lib/utils";

type View = "edit" | "history";

export default function PersonaPage() {
  const agentId = useAgentId();
  const persona = usePersona(agentId);
  const versions = usePersonaVersions(agentId);
  const rollback = useRollbackPersona(agentId);
  const [view, setView] = useState<View>("edit");

  return (
    <Page wide>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="display text-2xl font-medium">Persona</h2>
          <p className="text-sm text-muted-foreground">
            Who the agent is and what it knows. Every save is a new version; nothing is overwritten.
          </p>
        </div>
        <Segmented<View>
          label="Persona view"
          value={view}
          onChange={setView}
          options={[
            { value: "edit", label: "Edit" },
            { value: "history", label: `History${versions.data ? ` · ${versions.data.length}` : ""}` },
          ]}
        />
      </div>

      {!persona.data ? (
        <Skeleton className="h-[640px] rounded-2xl" />
      ) : view === "edit" ? (
        <PersonaEditor key={persona.data.version} agentId={agentId} persona={persona.data} />
      ) : (
        <VersionHistory
          versions={versions.data}
          current={persona.data.version}
          noun="persona"
          renderDiff={(from, to) => <PersonaDiff agentId={agentId} from={from} to={to} />}
          rollingBack={rollback.isPending}
          onRollback={(version) =>
            rollback.mutate(version, {
              onSuccess: (v) => toast.success(`Restored as persona v${v.version}`),
            })
          }
        />
      )}
    </Page>
  );
}

interface Draft {
  name: string;
  avatar: AvatarDraft;
  role_summary: string;
  system_prompt: string;
  tone: string;
  capabilities: string[];
  out_of_scope: string[];
  quality_standards: QualityStandard[];
  removeClaims: string[];
}

function toDraft(c: PersonaContent): Draft {
  return {
    name: c.name,
    avatar: {
      kind: c.avatar.kind ?? "monogram",
      emoji: c.avatar.kind === "emoji" ? c.avatar.value : "📒",
      hue: c.avatar.hue ?? 24,
    },
    role_summary: c.role_summary,
    system_prompt: c.system_prompt,
    tone: c.tone,
    capabilities: c.capabilities ?? [],
    out_of_scope: c.out_of_scope ?? [],
    quality_standards: c.quality_standards ?? [],
    removeClaims: [],
  };
}

function Card({
  title,
  description,
  children,
  className,
}: {
  title: string;
  description?: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={cn("surface p-5 sm:p-6", className)} aria-label={title}>
      <h3 className="text-base font-semibold">{title}</h3>
      {description && <p className="mt-0.5 mb-4 text-sm text-muted-foreground">{description}</p>}
      {!description && <div className="mb-4" />}
      {children}
    </section>
  );
}

function PersonaEditor({ agentId, persona }: { agentId: string; persona: PersonaVersion }) {
  const content = persona.content;
  const initial = useMemo(() => toDraft(content), [content]);
  const [draft, setDraft] = useState<Draft>(initial);
  const [note, setNote] = useState("");
  const update = useUpdatePersona(agentId);
  const dirty = JSON.stringify(draft) !== JSON.stringify(initial);
  const set = <K extends keyof Draft>(key: K, value: Draft[K]) => setDraft((d) => ({ ...d, [key]: value }));

  const citations = useMemo(() => new Map((content.citations ?? []).map((c) => [c.id, c])), [content.citations]);
  const claimsByDomain = useMemo(() => {
    const groups = new Map<string, NonNullable<PersonaContent["knowledge_summary"]>>();
    for (const claim of content.knowledge_summary ?? []) {
      groups.set(claim.domain, [...(groups.get(claim.domain) ?? []), claim]);
    }
    return [...groups.entries()];
  }, [content.knowledge_summary]);

  const avatar = avatarFor(draft.name || content.name, draft.avatar.kind, draft.avatar.emoji, draft.avatar.hue);

  const save = () => {
    update.mutate(
      {
        name: draft.name.trim() || content.name,
        avatar,
        role_summary: draft.role_summary,
        system_prompt: draft.system_prompt,
        tone: draft.tone,
        capabilities: draft.capabilities.map((c) => c.trim()).filter(Boolean),
        out_of_scope: draft.out_of_scope.map((c) => c.trim()).filter(Boolean),
        quality_standards: draft.quality_standards.filter((q) => q.statement.trim()),
        remove_claim_ids: draft.removeClaims,
        change_note: note.trim() || "Edited in the persona editor",
      },
      {
        onSuccess: (v) => {
          toast.success(`Saved as persona v${v.version}`);
          setNote("");
        },
      },
    );
  };

  return (
    <>
      <div className="grid gap-6 pb-28 xl:grid-cols-[minmax(0,1fr)_420px]">
        <div className="flex flex-col gap-6">
          <Card title="Identity">
            <div className="grid gap-6 sm:grid-cols-[auto_1fr]">
              <AgentSeal avatar={avatar} name={draft.name || content.name} size="xl" />
              <div className="flex flex-col gap-4">
                <Field label="Name">
                  {(ids) => (
                    <Input {...ids} value={draft.name} maxLength={80} onChange={(e) => set("name", e.target.value)} />
                  )}
                </Field>
                <AvatarEditor value={draft.avatar} onChange={(v) => set("avatar", v)} />
              </div>
            </div>
            <Field label="Role summary" className="mt-5">
              {(ids) => (
                <Textarea
                  {...ids}
                  value={draft.role_summary}
                  rows={3}
                  onChange={(e) => set("role_summary", e.target.value)}
                />
              )}
            </Field>
          </Card>

          <Card
            title="Voice and instructions"
            description="The system prompt is what the agent reads before every task."
          >
            <div className="flex flex-col gap-4">
              <Field label="Tone" hint="A few words: how it should sound to the people it works with.">
                {(ids) => <Input {...ids} value={draft.tone} onChange={(e) => set("tone", e.target.value)} />}
              </Field>
              <Field label="System prompt">
                {(ids) => (
                  <Textarea
                    {...ids}
                    value={draft.system_prompt}
                    rows={14}
                    onChange={(e) => set("system_prompt", e.target.value)}
                    className="font-mono text-[13px] leading-relaxed"
                  />
                )}
              </Field>
            </div>
          </Card>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card title="Capabilities" description="What it’s expected to do well.">
              <ListEditor
                label="Capabilities"
                value={draft.capabilities}
                onChange={(v) => set("capabilities", v)}
                placeholder="Add a capability"
              />
            </Card>
            <Card title="Out of scope" description="What it must decline and hand back to you.">
              <ListEditor
                label="Out of scope"
                value={draft.out_of_scope}
                onChange={(v) => set("out_of_scope", v)}
                placeholder="Add an exclusion"
              />
            </Card>
          </div>

          <Card
            title="Quality standards"
            description="The bar its work is held to. Cited standards keep their sources."
          >
            <ul className="flex flex-col gap-2">
              {draft.quality_standards.map((q, i) => (
                <li key={i} className="flex items-start gap-2">
                  <Input
                    value={q.statement}
                    aria-label={`Quality standard ${i + 1}`}
                    onChange={(e) =>
                      set(
                        "quality_standards",
                        draft.quality_standards.map((s, j) => (j === i ? { ...s, statement: e.target.value } : s)),
                      )
                    }
                  />
                  <span className="flex shrink-0 gap-1 pt-2">
                    {(q.citation_ids ?? []).map((id) => (
                      <CitationLink key={id} citation={citations.get(id)} id={id} />
                    ))}
                  </span>
                  <Button
                    variant="ghost"
                    size="icon-sm"
                    aria-label="Remove standard"
                    onClick={() =>
                      set(
                        "quality_standards",
                        draft.quality_standards.filter((_, j) => j !== i),
                      )
                    }
                  >
                    <Trash2 />
                  </Button>
                </li>
              ))}
            </ul>
            <Button
              variant="outline"
              size="sm"
              className="mt-3"
              onClick={() =>
                set("quality_standards", [...draft.quality_standards, { statement: "", citation_ids: [] }])
              }
            >
              Add standard
            </Button>
          </Card>
        </div>

        <div className="flex flex-col gap-6">
          <Card
            title="Education"
            description={`${content.knowledge_summary?.length ?? 0} cited claims from ${content.citations?.length ?? 0} sources. Remove any you don’t want it to rely on.`}
          >
            <div className="flex flex-col gap-5">
              {claimsByDomain.map(([domain, claims]) => (
                <div key={domain}>
                  <p className="eyebrow mb-2">{domain.replace(/_/g, " ")}</p>
                  <ul className="flex flex-col gap-2">
                    {claims.map((claim) => {
                      const removed = draft.removeClaims.includes(claim.id);
                      return (
                        <li
                          key={claim.id}
                          className={cn("group rounded-lg border p-2.5 transition-opacity", removed && "opacity-50")}
                        >
                          <p className={cn("text-sm", removed && "line-through")}>{claim.statement}</p>
                          <div className="mt-1.5 flex flex-wrap items-center gap-1">
                            {claim.citation_ids.map((id) => (
                              <CitationLink key={id} citation={citations.get(id)} id={id} />
                            ))}
                            <Button
                              variant="ghost"
                              size="xs"
                              className="ml-auto text-xs text-muted-foreground"
                              aria-pressed={removed}
                              onClick={() =>
                                set(
                                  "removeClaims",
                                  removed
                                    ? draft.removeClaims.filter((c) => c !== claim.id)
                                    : [...draft.removeClaims, claim.id],
                                )
                              }
                            >
                              {removed ? <Undo2 /> : <Trash2 />}
                              {removed ? "Keep" : "Remove"}
                            </Button>
                          </div>
                        </li>
                      );
                    })}
                  </ul>
                </div>
              ))}
              {claimsByDomain.length === 0 && <p className="text-sm text-muted-foreground">No cited claims yet.</p>}
            </div>
          </Card>

          {(content.research_gaps?.length ?? 0) > 0 && (
            <Card
              title="Known gaps"
              description="Topics it could not cover from public sources. It flags these instead of guessing."
            >
              <ul className="flex flex-col gap-2 text-sm">
                {content.research_gaps?.map((gap, i) => (
                  <li key={i} className="flex gap-2">
                    <span aria-hidden className="mt-2 size-1.5 shrink-0 rounded-full bg-unverifiable" />
                    <span>
                      {gap.description}{" "}
                      <span className="font-mono text-[11px] text-muted-foreground">
                        {GAP_REASONS[gap.reason] ?? gap.reason}
                      </span>
                    </span>
                  </li>
                ))}
              </ul>
            </Card>
          )}

          <Card title="Changelog">
            <ol className="flex flex-col gap-2 text-sm">
              {[...(content.changelog ?? [])]
                .reverse()
                .slice(0, 8)
                .map((entry) => (
                  <li key={entry.version} className="flex gap-3">
                    <span className="w-8 shrink-0 font-mono text-xs text-muted-foreground">v{entry.version}</span>
                    <span className="min-w-0">
                      {entry.summary}
                      <span className="block font-mono text-[11px] text-muted-foreground">
                        {entry.author} · {formatDateTime(entry.at)}
                      </span>
                    </span>
                  </li>
                ))}
            </ol>
          </Card>
        </div>
      </div>

      <AnimatePresence>
        {dirty && (
          <motion.div
            initial={{ y: 80, opacity: 0 }}
            animate={{ y: 0, opacity: 1 }}
            exit={{ y: 80, opacity: 0 }}
            transition={{ duration: 0.4, ease: ease.outExpo }}
            className="fixed inset-x-4 bottom-4 z-40 mx-auto max-w-3xl lg:left-[calc(264px+1rem)]"
            role="region"
            aria-label="Unsaved changes"
          >
            <div className="surface flex flex-col gap-2 p-3 shadow-2xl sm:flex-row sm:items-center">
              <p className="px-1 text-sm font-medium whitespace-nowrap">Unsaved changes</p>
              <Input
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder="What changed and why (for the audit trail)"
                aria-label="Change note"
                className="sm:flex-1"
              />
              <div className="flex gap-2">
                <Button variant="ghost" onClick={() => setDraft(initial)}>
                  Discard
                </Button>
                <Button onClick={save} disabled={update.isPending}>
                  {update.isPending ? <LoaderCircle className="animate-spin" /> : <Save />}
                  Save as v{persona.version + 1}
                </Button>
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </>
  );
}

function PersonaDiff({ agentId, from, to }: { agentId: string; from: number; to: number }) {
  const diff = usePersonaDiff(agentId, from, to);
  if (!diff.data) return <Skeleton className="h-48 rounded-xl" />;
  return <DiffView changes={diff.data.changes} />;
}

function CitationLink({ citation, id }: { citation: Citation | undefined; id: string }) {
  if (!citation) return <span className="font-mono text-[10px] text-muted-foreground">{id}</span>;
  return (
    <a
      href={citation.url}
      target="_blank"
      rel="noreferrer noopener"
      title={`${citation.title} — ${hostOf(citation.url)}`}
      className="inline-flex items-center gap-1 rounded-md bg-[color-mix(in_oklch,var(--signal)_14%,transparent)] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-signal-ink hover:underline"
    >
      {id}
      <ExternalLink className="size-2.5" aria-hidden />
    </a>
  );
}
