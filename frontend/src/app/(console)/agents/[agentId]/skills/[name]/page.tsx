"use client";

import { ArrowDown, ArrowLeft, ArrowUp, Download, LoaderCircle, Plus, Save, Trash2, X } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { type ReactNode, useMemo, useState } from "react";
import { toast } from "sonner";

import { useAgentId } from "@/components/agent/agent-frame";
import { Field } from "@/components/form/field";
import { ListEditor } from "@/components/form/list-editor";
import { Page } from "@/components/page/page";
import { OriginBadge } from "@/components/skills/skill-parts";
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
import { Input } from "@/components/ui/input";
import { Segmented } from "@/components/ui/segmented";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { DiffView, diffObjects } from "@/components/versions/diff-view";
import { VersionHistory } from "@/components/versions/version-history";
import {
  skillDownloads,
  useRetireSkill,
  useRollbackSkill,
  useSkill,
  useSkillVersion,
  useUpdateSkill,
} from "@/lib/api/queries";
import type { SkillContent, SkillDetail, SkillStep } from "@/lib/api/types";
import { formatDateTime } from "@/lib/format";
import { cn } from "@/lib/utils";

type View = "preview" | "edit" | "history";
const DESCRIPTION_MAX = 200;

export default function SkillDetailPage() {
  const agentId = useAgentId();
  const params = useParams<{ name: string }>();
  const name = decodeURIComponent(params.name);
  const router = useRouter();
  const skill = useSkill(agentId, name);
  const rollback = useRollbackSkill(agentId, name);
  const retire = useRetireSkill(agentId);
  const [view, setView] = useState<View>("preview");
  const [confirmRetire, setConfirmRetire] = useState(false);
  const s = skill.data;

  if (skill.isError) {
    return (
      <Page wide>
        <p className="text-sm text-muted-foreground">
          This skill doesn’t exist or was retired.{" "}
          <Link className="underline" href={`/agents/${agentId}/skills`}>
            Back to skills
          </Link>
        </p>
      </Page>
    );
  }

  return (
    <Page wide>
      <Link
        href={`/agents/${agentId}/skills`}
        className="mb-4 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
      >
        <ArrowLeft className="size-4" aria-hidden /> All skills
      </Link>
      {!s ? (
        <Skeleton className="h-[560px] rounded-2xl" />
      ) : (
        <>
          <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
            <div className="min-w-0">
              <div className="mb-2 flex flex-wrap items-center gap-2">
                <OriginBadge origin={s.origin} />
                <span className="font-mono text-xs text-muted-foreground">
                  v{s.version} · persona v{s.persona_version} · {s.license || "no license set"}
                </span>
              </div>
              <h2 className="display text-2xl font-medium">{s.title}</h2>
              <p className="font-mono text-sm break-all text-signal-ink">{s.name}/</p>
              <p className="mt-2 max-w-3xl text-sm text-muted-foreground">{s.description}</p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Segmented<View>
                label="Skill view"
                value={view}
                onChange={setView}
                options={[
                  { value: "preview", label: "Files" },
                  { value: "edit", label: "Edit" },
                  { value: "history", label: `History · ${s.versions.length}` },
                ]}
              />
              <Button asChild variant="outline">
                <a href={skillDownloads.skill(agentId, s.name)} download>
                  <Download data-icon="inline-start" /> Download .zip
                </a>
              </Button>
              <Button variant="ghost" size="icon" aria-label="Retire skill" onClick={() => setConfirmRetire(true)}>
                <Trash2 />
              </Button>
            </div>
          </div>

          {view === "preview" && <SkillFiles files={s.files} />}
          {view === "edit" && (
            <SkillEditor key={s.version} agentId={agentId} skill={s} onSaved={() => setView("preview")} />
          )}
          {view === "history" && (
            <VersionHistory
              versions={s.versions}
              current={s.version}
              noun="skill"
              renderDiff={(from, to) => <SkillDiff agentId={agentId} name={s.name} from={from} to={to} />}
              rollingBack={rollback.isPending}
              onRollback={(version) =>
                rollback.mutate(version, { onSuccess: (d) => toast.success(`Restored as v${d.version}`) })
              }
            />
          )}

          <AlertDialog open={confirmRetire} onOpenChange={setConfirmRetire}>
            <AlertDialogContent>
              <AlertDialogHeader>
                <AlertDialogTitle>Retire {s.name}?</AlertDialogTitle>
                <AlertDialogDescription>
                  It leaves the library and downloads. Its history is kept, and generating skills again brings it back
                  as a new version.
                </AlertDialogDescription>
              </AlertDialogHeader>
              <AlertDialogFooter>
                <AlertDialogCancel>Cancel</AlertDialogCancel>
                <AlertDialogAction
                  onClick={() =>
                    retire.mutate(s.name, {
                      onSuccess: () => {
                        toast.success(`${s.name} retired`);
                        router.push(`/agents/${agentId}/skills`);
                      },
                    })
                  }
                >
                  Retire skill
                </AlertDialogAction>
              </AlertDialogFooter>
            </AlertDialogContent>
          </AlertDialog>
        </>
      )}
    </Page>
  );
}

function SkillFiles({ files }: { files: Record<string, string> }) {
  const paths = Object.keys(files).sort((a, b) => (a === "SKILL.md" ? -1 : b === "SKILL.md" ? 1 : a.localeCompare(b)));
  const [active, setActive] = useState(paths[0] ?? "SKILL.md");
  return (
    <div className="grid gap-4 lg:grid-cols-[240px_minmax(0,1fr)]">
      <nav aria-label="Skill files" className="surface self-start p-2">
        <ul className="flex flex-col gap-0.5">
          {paths.map((path) => (
            <li key={path}>
              <button
                type="button"
                aria-current={path === active ? "true" : undefined}
                onClick={() => setActive(path)}
                className={cn(
                  "w-full truncate rounded-md px-2.5 py-1.5 text-left font-mono text-xs transition-colors",
                  path === active ? "bg-muted text-foreground" : "text-muted-foreground hover:text-foreground",
                )}
              >
                {path}
              </button>
            </li>
          ))}
        </ul>
      </nav>
      <section className="surface min-w-0 overflow-hidden" aria-label={active}>
        <div className="border-b px-4 py-2 font-mono text-xs text-muted-foreground">{active}</div>
        <pre
          tabIndex={0}
          className="max-h-[70vh] overflow-auto p-4 font-mono text-[13px] leading-relaxed whitespace-pre-wrap"
        >
          {files[active] ?? ""}
        </pre>
      </section>
    </div>
  );
}

// ── Edit ────────────────────────────────────────────────────────────────────

interface Draft {
  title: string;
  description: string;
  when_to_use: string[];
  inputs: string[];
  steps: SkillStep[];
  quality_checks: string[];
  escalate_when: string[];
  out_of_scope: string[];
  example_request: string;
  example_outcome: string;
}

function toDraft(c: SkillContent): Draft {
  return {
    title: c.title,
    description: c.description,
    when_to_use: c.when_to_use ?? [],
    inputs: c.inputs ?? [],
    steps: (c.steps ?? []).map((step) => ({ ...step, citation_ids: step.citation_ids ?? [] })),
    quality_checks: c.quality_checks ?? [],
    escalate_when: c.escalate_when ?? [],
    out_of_scope: c.out_of_scope ?? [],
    example_request: c.example_request ?? "",
    example_outcome: c.example_outcome ?? "",
  };
}

function Block({ title, description, children }: { title: string; description?: string; children: ReactNode }) {
  return (
    <section className="surface p-5" aria-label={title}>
      <h3 className="text-base font-semibold">{title}</h3>
      {description && <p className="mt-0.5 text-sm text-muted-foreground">{description}</p>}
      <div className="mt-4">{children}</div>
    </section>
  );
}

function SkillEditor({ agentId, skill, onSaved }: { agentId: string; skill: SkillDetail; onSaved: () => void }) {
  const initial = useMemo(() => toDraft(skill.content), [skill.content]);
  const [draft, setDraft] = useState<Draft>(initial);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const update = useUpdateSkill(agentId, skill.name);
  const dirty = JSON.stringify(draft) !== JSON.stringify(initial);
  const set = <K extends keyof Draft>(key: K, value: Draft[K]) => setDraft((d) => ({ ...d, [key]: value }));

  if (skill.content.raw_markdown) {
    return (
      <p className="tint-unverifiable rounded-lg px-4 py-3 text-sm">
        This is your imported original. Use <strong>Refine my skills</strong> on the Skills tab: the education rewrites
        it into an editable, cited version and keeps this one as history.
      </p>
    );
  }

  const setStep = (i: number, patch: Partial<SkillStep>) =>
    set(
      "steps",
      draft.steps.map((step, j) => (j === i ? { ...step, ...patch } : step)),
    );
  const moveStep = (i: number, by: number) => {
    const steps = [...draft.steps];
    const [step] = steps.splice(i, 1);
    steps.splice(i + by, 0, step);
    set("steps", steps);
  };
  const descriptionLeft = DESCRIPTION_MAX - draft.description.length;

  const save = () => {
    setError(null);
    update.mutate(
      { ...draft, steps: draft.steps.filter((s) => s.title.trim() || s.detail.trim()), change_note: note.trim() },
      {
        onSuccess: (d) => {
          toast.success(`Saved as v${d.version}`);
          onSaved();
        },
        onError: (e) => setError(e.message),
      },
    );
  };

  return (
    <div className="flex flex-col gap-5 pb-24">
      <Block title="Trigger" description="Assistants read the description to decide when to use the skill.">
        <div className="grid gap-4">
          <Field label="Title">
            {(ids) => (
              <Input {...ids} value={draft.title} maxLength={120} onChange={(e) => set("title", e.target.value)} />
            )}
          </Field>
          <Field
            label="Description"
            hint={`What it does and when to use it, in the third person · ${descriptionLeft} characters left`}
            error={descriptionLeft < 0 ? `Keep it to ${DESCRIPTION_MAX} characters.` : null}
          >
            {(ids) => (
              <Textarea
                {...ids}
                rows={3}
                value={draft.description}
                onChange={(e) => set("description", e.target.value.replace(/[<>]/g, ""))}
              />
            )}
          </Field>
          <ListEditor
            label="When to use"
            value={draft.when_to_use}
            onChange={(v) => set("when_to_use", v)}
            placeholder="A situation that should trigger this skill"
            maxItems={12}
          />
        </div>
      </Block>

      <Block title="Workflow" description="Ordered steps. Citations come from the research and are kept as they are.">
        <ListEditor
          label="Gather first"
          value={draft.inputs}
          onChange={(v) => set("inputs", v)}
          placeholder="Something to collect before starting"
          maxItems={12}
        />
        <ol className="mt-5 flex flex-col gap-3">
          {draft.steps.map((step, i) => (
            <li key={i} className="rounded-xl border bg-card p-3">
              <div className="mb-2 flex items-center gap-2">
                <span className="font-mono text-xs text-muted-foreground">Step {i + 1}</span>
                {(step.citation_ids ?? []).length > 0 && (
                  <span className="tint-signal rounded px-1.5 font-mono text-[11px]">
                    {(step.citation_ids ?? []).join(", ")}
                  </span>
                )}
                <span className="ml-auto flex gap-1">
                  <Button
                    variant="ghost"
                    size="icon-xs"
                    aria-label={`Move step ${i + 1} up`}
                    disabled={i === 0}
                    onClick={() => moveStep(i, -1)}
                  >
                    <ArrowUp />
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon-xs"
                    aria-label={`Move step ${i + 1} down`}
                    disabled={i === draft.steps.length - 1}
                    onClick={() => moveStep(i, 1)}
                  >
                    <ArrowDown />
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon-xs"
                    aria-label={`Remove step ${i + 1}`}
                    disabled={draft.steps.length === 1}
                    onClick={() =>
                      set(
                        "steps",
                        draft.steps.filter((_, j) => j !== i),
                      )
                    }
                  >
                    <X />
                  </Button>
                </span>
              </div>
              <Input
                aria-label={`Step ${i + 1} title`}
                value={step.title}
                maxLength={160}
                onChange={(e) => setStep(i, { title: e.target.value })}
                className="mb-2 font-medium"
              />
              <Textarea
                aria-label={`Step ${i + 1} detail`}
                rows={2}
                value={step.detail}
                maxLength={900}
                onChange={(e) => setStep(i, { detail: e.target.value })}
              />
            </li>
          ))}
        </ol>
        <Button
          variant="outline"
          size="sm"
          className="mt-3"
          disabled={draft.steps.length >= 20}
          onClick={() => set("steps", [...draft.steps, { title: "", detail: "", citation_ids: [] }])}
        >
          <Plus data-icon="inline-start" /> Add step
        </Button>
      </Block>

      <div className="grid gap-5 lg:grid-cols-3">
        <Block title="Quality checks">
          <ListEditor
            label="Quality checks"
            value={draft.quality_checks}
            onChange={(v) => set("quality_checks", v)}
            placeholder="A check before finishing"
            maxItems={15}
          />
        </Block>
        <Block title="Stop and ask a human">
          <ListEditor
            label="Escalate when"
            value={draft.escalate_when}
            onChange={(v) => set("escalate_when", v)}
            placeholder="A situation that needs a person"
            maxItems={12}
          />
        </Block>
        <Block title="Out of scope">
          <ListEditor
            label="Out of scope"
            value={draft.out_of_scope}
            onChange={(v) => set("out_of_scope", v)}
            placeholder="Something this skill must not do"
            maxItems={12}
          />
        </Block>
      </div>

      <Block title="Example">
        <div className="grid gap-4 md:grid-cols-2">
          <Field label="Request" optional>
            {(ids) => (
              <Textarea
                {...ids}
                rows={3}
                maxLength={600}
                value={draft.example_request}
                onChange={(e) => set("example_request", e.target.value)}
              />
            )}
          </Field>
          <Field label="A good result" optional>
            {(ids) => (
              <Textarea
                {...ids}
                rows={3}
                maxLength={1200}
                value={draft.example_outcome}
                onChange={(e) => set("example_outcome", e.target.value)}
              />
            )}
          </Field>
        </div>
      </Block>

      {dirty && (
        <div
          role="region"
          aria-label="Unsaved changes"
          className="surface fixed inset-x-4 bottom-4 z-40 mx-auto flex max-w-3xl flex-wrap items-center gap-3 p-3 shadow-2xl lg:left-[calc(264px+1rem)]"
        >
          <p className="px-1 text-sm font-medium whitespace-nowrap">Unsaved changes</p>
          <Input
            aria-label="Change note"
            placeholder="What changed? (optional)"
            value={note}
            maxLength={500}
            onChange={(e) => setNote(e.target.value)}
            className="min-w-48 flex-1"
          />
          {error && (
            <p role="alert" className="tint-contradicted w-full rounded px-2 py-1 text-sm">
              {error}
            </p>
          )}
          <Button variant="ghost" onClick={() => setDraft(initial)}>
            Discard
          </Button>
          <Button onClick={save} disabled={update.isPending || descriptionLeft < 0 || !draft.title.trim()}>
            {update.isPending ? <LoaderCircle className="animate-spin" /> : <Save data-icon="inline-start" />}
            Save as v{skill.version + 1}
          </Button>
        </div>
      )}
    </div>
  );
}

// ── History ─────────────────────────────────────────────────────────────────

function comparable(c: SkillContent): Record<string, unknown> {
  return {
    title: c.title,
    description: c.description,
    when_to_use: c.when_to_use ?? [],
    inputs: c.inputs ?? [],
    steps: (c.steps ?? []).map((s) => `${s.title} — ${s.detail}`),
    quality_checks: c.quality_checks ?? [],
    escalate_when: c.escalate_when ?? [],
    out_of_scope: c.out_of_scope ?? [],
    example_request: c.example_request ?? "",
    example_outcome: c.example_outcome ?? "",
    sources: (c.sources ?? []).map((s) => `${s.id} ${s.title}`),
    imported_skill_md: c.raw_markdown ?? "",
  };
}

function SkillDiff({ agentId, name, from, to }: { agentId: string; name: string; from: number; to: number }) {
  const a = useSkillVersion(agentId, name, from);
  const b = useSkillVersion(agentId, name, to);
  if (!a.data || !b.data) return <Skeleton className="h-64 rounded-xl" />;
  return (
    <div>
      <p className="mb-4 text-xs text-muted-foreground">
        v{from} · {formatDateTime(a.data.created_at)} → v{to} · {formatDateTime(b.data.created_at)}
      </p>
      <DiffView changes={diffObjects(comparable(a.data.content), comparable(b.data.content))} />
    </div>
  );
}
