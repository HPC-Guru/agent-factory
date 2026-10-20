"use client";

import { ArrowRight, LoaderCircle, Sparkles } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, type ReactNode, useState } from "react";

import { AgentSeal } from "@/components/agent/agent-seal";
import { AutonomyPicker } from "@/components/agent/autonomy-picker";
import { AvatarEditor, type AvatarDraft } from "@/components/agent/avatar-editor";
import { BringYourOwn } from "@/components/agent/bring-your-own";
import { SourceTypePicker } from "@/components/agent/source-type-picker";
import { Field } from "@/components/form/field";
import { Page, PageHeader } from "@/components/page/page";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useAgents, useCreateAgent } from "@/lib/api/queries";
import type { AutonomyLevel, Seed, SourceType } from "@/lib/api/types";
import { avatarFor, hueFor, suggestAgentName } from "@/lib/avatar";
import { AUTONOMY, SOURCE_TYPES } from "@/lib/domain";
import { EXAMPLE_JOBS, exampleById } from "@/lib/examples";
import { ease } from "@/lib/motion";

const MIN_JOB = 40;
const MAX_JOB = 20_000;

function Section({
  n,
  title,
  description,
  id,
  children,
}: {
  n: string;
  title: string;
  description: string;
  id: string;
  children: ReactNode;
}) {
  return (
    <section
      aria-labelledby={id}
      className="grid gap-5 border-t py-8 first:border-t-0 first:pt-0 md:grid-cols-[180px_1fr]"
    >
      <div>
        <p className="font-mono text-xs text-signal-ink">{n}</p>
        <h2 id={id} className="display mt-1 text-xl font-medium">
          {title}
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">{description}</p>
      </div>
      <div className="min-w-0">{children}</div>
    </section>
  );
}

export function CreateAgentScreen() {
  const router = useRouter();
  const params = useSearchParams();
  const agents = useAgents();
  const create = useCreateAgent();

  const [job, setJob] = useState(() => exampleById(params.get("example"))?.description ?? "");
  const [name, setName] = useState("");
  const [autonomy, setAutonomy] = useState<AutonomyLevel>("supervised");
  const [sources, setSources] = useState<SourceType[]>(["web", "docs", "pdf", "youtube"]);
  const [avatar, setAvatar] = useState<AvatarDraft | null>(null);
  const [seed, setSeed] = useState<Seed | null>(null);
  const [error, setError] = useState<string | null>(null);

  const suggested = seed?.persona?.name || suggestAgentName(agents.data);
  const finalName = name.trim() || suggested;
  const draft: AvatarDraft = avatar ?? { kind: "monogram", emoji: "📒", hue: hueFor(finalName) };
  const avatarSpec = avatarFor(finalName, draft.kind, draft.emoji, draft.hue);
  const jobLength = job.trim().length;
  const jobTooShort = jobLength > 0 && jobLength < MIN_JOB;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    create.mutate(
      {
        job_description: job.trim(),
        name: finalName,
        autonomy_level: autonomy,
        source_types: sources,
        avatar: avatarSpec,
        seed,
      },
      {
        onSuccess: (result) => router.push(`/agents/${result.agent.id}/education`),
        onError: (e) => setError(e.message),
      },
    );
  };

  return (
    <Page wide>
      <PageHeader
        eyebrow="Commission an agent"
        title="Describe the job"
        description="Write it the way you’d brief a new hire. The agent turns it into a research plan, studies public sources, and reports when it’s ready."
      />

      <form onSubmit={submit} className="grid gap-10 lg:grid-cols-[minmax(0,1fr)_340px]" noValidate>
        <div>
          <Section n="01" id="sec-job" title="The job" description="Tasks, context, standards it must meet.">
            <Field
              label="Job description"
              hint={`${jobLength.toLocaleString()} characters · at least ${MIN_JOB}`}
              error={jobTooShort ? `Add a little more detail — at least ${MIN_JOB} characters.` : null}
            >
              {(ids) => (
                <Textarea
                  {...ids}
                  value={job}
                  onChange={(e) => setJob(e.target.value.slice(0, MAX_JOB))}
                  rows={9}
                  placeholder="e.g. Bookkeeper for a 12-person landscaping company. Reconcile accounts monthly, chase receipts, prepare month-end reports…"
                  className="min-h-56 resize-y bg-card text-[15px] leading-relaxed"
                  required
                />
              )}
            </Field>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <span className="text-xs text-muted-foreground">Try:</span>
              {EXAMPLE_JOBS.map((example) => (
                <button
                  key={example.id}
                  type="button"
                  onClick={() => setJob(example.description)}
                  className="inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs text-muted-foreground transition-colors hover:border-signal hover:text-foreground"
                >
                  <Sparkles className="size-3 text-signal-ink" aria-hidden />
                  {example.title}
                </button>
              ))}
            </div>
          </Section>

          <Section n="02" id="sec-identity" title="Identity" description="Name and insignia. Both can change later.">
            <div className="flex flex-col gap-5">
              <Field label="Name" hint={`Leave blank to use “${suggested}”.`} optional>
                {(ids) => (
                  <Input
                    {...ids}
                    value={name}
                    maxLength={80}
                    placeholder={suggested}
                    onChange={(e) => setName(e.target.value)}
                  />
                )}
              </Field>
              <AvatarEditor value={draft} onChange={setAvatar} />
            </div>
          </Section>

          <Section n="03" id="sec-autonomy" title="Autonomy" description="How much it may do without asking.">
            <AutonomyPicker value={autonomy} onChange={setAutonomy} labelledBy="sec-autonomy" />
            <p className="mt-3 text-xs text-muted-foreground">
              At every level it never spends money, handles credentials or payment data, or creates accounts.
            </p>
          </Section>

          <Section n="04" id="sec-sources" title="Sources" description="Where it may study. Public material only.">
            <SourceTypePicker value={sources} onChange={setSources} labelledBy="sec-sources" />
          </Section>

          <Section
            n="05"
            id="sec-byo"
            title="Bring your own"
            description="Optional. Start from an existing persona and skills; the education refines them."
          >
            <BringYourOwn seed={seed} onChange={setSeed} />
          </Section>
        </div>

        <aside className="lg:sticky lg:top-8 lg:self-start">
          <div className="surface overflow-hidden">
            <div className="matrix flex flex-col items-center border-b bg-sunken/70 px-6 pt-8 pb-6 text-center">
              <AgentSeal avatar={avatarSpec} name={finalName} size="xl" />
              <AnimatePresence mode="wait" initial={false}>
                <motion.p
                  key={finalName}
                  initial={{ opacity: 0, y: 4 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -4 }}
                  transition={{ duration: 0.2, ease: ease.outExpo }}
                  className="display mt-4 text-2xl font-medium"
                >
                  {finalName}
                </motion.p>
              </AnimatePresence>
              <p className="eyebrow mt-1">Dossier · draft</p>
            </div>
            <dl className="grid gap-3 p-5 text-sm">
              <div className="flex justify-between gap-4">
                <dt className="text-muted-foreground">Autonomy</dt>
                <dd className="font-medium">{AUTONOMY[autonomy].label}</dd>
              </div>
              <div className="flex justify-between gap-4">
                <dt className="text-muted-foreground">Studies</dt>
                <dd className="text-right font-medium">{sources.map((s) => SOURCE_TYPES[s].label).join(", ")}</dd>
              </div>
              {seed && (
                <div className="flex justify-between gap-4">
                  <dt className="text-muted-foreground">Starts from</dt>
                  <dd className="text-right font-medium">
                    {[seed.persona ? "your persona" : null, seed.skills?.length ? `${seed.skills.length} skills` : null]
                      .filter(Boolean)
                      .join(" + ")}
                  </dd>
                </div>
              )}
              <div className="flex justify-between gap-4">
                <dt className="text-muted-foreground">Brief</dt>
                <dd className="font-mono tabular">{jobLength.toLocaleString()} chars</dd>
              </div>
            </dl>
            <div className="border-t p-5">
              {error && (
                <p role="alert" className="tint-contradicted mb-3 rounded-lg px-3 py-2 text-sm">
                  {error}
                </p>
              )}
              <Button
                type="submit"
                size="lg"
                className="h-11 w-full text-[15px]"
                disabled={jobLength < MIN_JOB || create.isPending}
              >
                {create.isPending ? <LoaderCircle className="animate-spin" /> : null}
                Commission {finalName}
                {!create.isPending && <ArrowRight data-icon="inline-end" />}
              </Button>
              <p className="mt-3 text-center text-xs text-muted-foreground">
                Research usually takes a few minutes. You can watch it live.
              </p>
            </div>
          </div>
        </aside>
      </form>
    </Page>
  );
}
