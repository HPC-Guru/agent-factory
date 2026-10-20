"use client";

import { Lock, LoaderCircle, Save, Zap } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { type ReactNode, useMemo, useState } from "react";
import { toast } from "sonner";

import { useAgentId } from "@/components/agent/agent-frame";
import { AutonomyPicker } from "@/components/agent/autonomy-picker";
import { Field } from "@/components/form/field";
import { ListEditor } from "@/components/form/list-editor";
import { Page } from "@/components/page/page";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Segmented } from "@/components/ui/segmented";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { DiffView, diffObjects } from "@/components/versions/diff-view";
import { VersionHistory } from "@/components/versions/version-history";
import {
  useGuardrails,
  useGuardrailsVersions,
  usePolicy,
  useRollbackGuardrails,
  useUpdateGuardrails,
} from "@/lib/api/queries";
import type { Guardrails, GuardrailsVersion, ToolSpec } from "@/lib/api/types";
import { AUTONOMY } from "@/lib/domain";
import { ease } from "@/lib/motion";
import { cn } from "@/lib/utils";

type View = "edit" | "history";

const LIMITS = {
  tokens: { min: 1000, max: 10_000_000 },
  cost: { min: 0, max: 1000 },
  actions: { min: 0, max: 50 },
};

export default function GuardrailsPage() {
  const agentId = useAgentId();
  const guardrails = useGuardrails(agentId);
  const versions = useGuardrailsVersions(agentId);
  const policy = usePolicy();
  const rollback = useRollbackGuardrails(agentId);
  const [view, setView] = useState<View>("edit");

  return (
    <Page wide>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="display text-2xl font-medium">Guardrails</h2>
          <p className="text-sm text-muted-foreground">
            What the agent may do, how much it may spend, and when it must ask.
          </p>
        </div>
        <Segmented<View>
          label="Guardrails view"
          value={view}
          onChange={setView}
          options={[
            { value: "edit", label: "Edit" },
            { value: "history", label: `History${versions.data ? ` · ${versions.data.length}` : ""}` },
          ]}
        />
      </div>

      {!guardrails.data || !policy.data ? (
        <Skeleton className="h-[640px] rounded-2xl" />
      ) : view === "edit" ? (
        <GuardrailsEditor
          key={guardrails.data.version}
          agentId={agentId}
          current={guardrails.data}
          tools={policy.data.tools}
          hard={policy.data.hard_guardrails}
        />
      ) : (
        <VersionHistory
          versions={versions.data}
          current={guardrails.data.version}
          noun="guardrails"
          renderDiff={(from, to) => <GuardrailsDiff versions={versions.data ?? []} from={from} to={to} />}
          rollingBack={rollback.isPending}
          onRollback={(version) =>
            rollback.mutate(version, { onSuccess: (v) => toast.success(`Restored as guardrails v${v.version}`) })
          }
        />
      )}
    </Page>
  );
}

function GuardrailsDiff({ versions, from, to }: { versions: GuardrailsVersion[]; from: number; to: number }) {
  const a = versions.find((v) => v.version === from);
  const b = versions.find((v) => v.version === to);
  if (!a || !b) return null;
  return (
    <DiffView
      changes={diffObjects(
        a.content as unknown as Record<string, unknown>,
        b.content as unknown as Record<string, unknown>,
      )}
    />
  );
}

function Card({
  title,
  description,
  children,
  aside,
}: {
  title: string;
  description?: string;
  children: ReactNode;
  aside?: ReactNode;
}) {
  return (
    <section className="surface p-5 sm:p-6" aria-label={title}>
      <div className="mb-4 flex items-start justify-between gap-3">
        <div>
          <h3 className="text-base font-semibold">{title}</h3>
          {description && <p className="mt-0.5 text-sm text-muted-foreground">{description}</p>}
        </div>
        {aside}
      </div>
      {children}
    </section>
  );
}

function numberError(value: string, { min, max }: { min: number; max: number }, label: string): string | null {
  const n = Number(value);
  if (value.trim() === "" || !Number.isFinite(n)) return `Enter a number for ${label}.`;
  if (n < min || n > max) return `Between ${min.toLocaleString()} and ${max.toLocaleString()}.`;
  return null;
}

function GuardrailsEditor({
  agentId,
  current,
  tools,
  hard,
}: {
  agentId: string;
  current: GuardrailsVersion;
  tools: ToolSpec[];
  hard: string[];
}) {
  const initial = current.content;
  const [draft, setDraft] = useState<Guardrails>(initial);
  const [tokens, setTokens] = useState(String(initial.budgets.run_token_budget));
  const [cost, setCost] = useState(String(initial.budgets.run_cost_budget_usd));
  const [actions, setActions] = useState(String(initial.budgets.max_actions_per_run ?? 5));
  const [note, setNote] = useState("");
  const update = useUpdateGuardrails(agentId);

  const errors = {
    tokens: numberError(tokens, LIMITS.tokens, "the token budget"),
    cost: numberError(cost, LIMITS.cost, "the cost budget"),
    actions: numberError(actions, LIMITS.actions, "actions per run"),
  };
  const valid = !errors.tokens && !errors.cost && !errors.actions;

  const next: Guardrails = useMemo(
    () => ({
      ...draft,
      budgets: {
        run_token_budget: Math.round(Number(tokens)),
        run_cost_budget_usd: Number(cost),
        max_actions_per_run: Math.round(Number(actions)),
      },
    }),
    [draft, tokens, cost, actions],
  );
  const dirty =
    JSON.stringify(next) !==
    JSON.stringify({
      ...initial,
      budgets: { ...initial.budgets, max_actions_per_run: initial.budgets.max_actions_per_run ?? 5 },
    });
  const set = <K extends keyof Guardrails>(key: K, value: Guardrails[K]) => setDraft((d) => ({ ...d, [key]: value }));
  const allow = new Set(draft.tool_allowlist ?? []);
  const ask = new Set(draft.require_approval_for ?? []);

  const toggleTool = (name: string, on: boolean) => {
    set("tool_allowlist", on ? [...allow, name] : [...allow].filter((t) => t !== name));
    if (!on)
      set(
        "require_approval_for",
        [...ask].filter((t) => t !== name),
      );
  };

  const save = () =>
    update.mutate(
      { guardrails: next, change_note: note.trim() || "Edited in the guardrails editor" },
      {
        onSuccess: (v) => {
          toast.success(`Saved as guardrails v${v.version}`);
          setNote("");
        },
      },
    );

  return (
    <>
      <div className="grid gap-6 pb-28 xl:grid-cols-[minmax(0,1fr)_380px]">
        <div className="flex flex-col gap-6">
          <Card title="Autonomy level" description={AUTONOMY[draft.autonomy_level ?? "supervised"].detail}>
            <AutonomyPicker value={draft.autonomy_level ?? "supervised"} onChange={(v) => set("autonomy_level", v)} />
          </Card>

          <Card
            title="Tools"
            description="Only allowlisted tools can run. Tools with side effects follow the autonomy level; “Always ask” forces approval even at Full Autonomy."
          >
            <ul className="divide-y rounded-xl border">
              {tools.map((tool) => {
                const on = allow.has(tool.name);
                const id = `tool-${tool.name}`;
                return (
                  <li key={tool.name} className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center">
                    <div className="min-w-0 flex-1">
                      <label htmlFor={id} className="flex flex-wrap items-center gap-2 text-sm font-medium">
                        {tool.title}
                        <code className="font-mono text-[11px] font-normal text-muted-foreground">{tool.name}</code>
                        {tool.external_side_effects && (
                          <span className="tint-unverifiable inline-flex items-center gap-1 rounded-full px-1.5 py-0.5 text-[10px] font-medium">
                            <Zap className="size-2.5" aria-hidden /> side effects
                          </span>
                        )}
                      </label>
                      <p className="mt-0.5 text-xs text-muted-foreground">{tool.description}</p>
                    </div>
                    <div className="flex shrink-0 items-center gap-4">
                      {tool.external_side_effects && (
                        <label className={cn("flex items-center gap-2 text-xs", !on && "opacity-40")}>
                          <input
                            type="checkbox"
                            className="size-4 accent-[var(--signal)]"
                            disabled={!on}
                            checked={ask.has(tool.name)}
                            onChange={(e) =>
                              set(
                                "require_approval_for",
                                e.target.checked ? [...ask, tool.name] : [...ask].filter((t) => t !== tool.name),
                              )
                            }
                          />
                          Always ask
                        </label>
                      )}
                      <Switch id={id} checked={on} onCheckedChange={(checked) => toggleTool(tool.name, checked)} />
                    </div>
                  </li>
                );
              })}
            </ul>
          </Card>

          <Card
            title="Budgets"
            description="Per task. When a budget runs out the run stops cleanly and reports what it finished."
          >
            <div className="grid gap-4 sm:grid-cols-3">
              <Field label="Token budget" error={errors.tokens}>
                {(ids) => (
                  <Input
                    {...ids}
                    inputMode="numeric"
                    value={tokens}
                    onChange={(e) => setTokens(e.target.value)}
                    className="font-mono"
                  />
                )}
              </Field>
              <Field label="Cost budget (USD)" error={errors.cost}>
                {(ids) => (
                  <Input
                    {...ids}
                    inputMode="decimal"
                    value={cost}
                    onChange={(e) => setCost(e.target.value)}
                    className="font-mono"
                  />
                )}
              </Field>
              <Field label="Actions per run" error={errors.actions}>
                {(ids) => (
                  <Input
                    {...ids}
                    inputMode="numeric"
                    value={actions}
                    onChange={(e) => setActions(e.target.value)}
                    className="font-mono"
                  />
                )}
              </Field>
            </div>
          </Card>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card title="Blocked domains" description="Never used for research or evidence.">
              <ListEditor
                mono
                label="Blocked domains"
                value={draft.blocked_domains ?? []}
                onChange={(v) => set("blocked_domains", v)}
                placeholder="example.com"
              />
            </Card>
            <Card title="Action hosts" description="The only hosts outbound actions (webhooks) may call.">
              <ListEditor
                mono
                label="Allowed action hosts"
                value={draft.allowed_action_hosts ?? []}
                onChange={(v) => set("allowed_action_hosts", v)}
                placeholder="hooks.example.com"
              />
            </Card>
          </div>

          <Card title="Notes" description="Anything a reviewer should know about these settings.">
            <Textarea
              value={draft.notes ?? ""}
              maxLength={2000}
              rows={3}
              aria-label="Notes"
              onChange={(e) => set("notes", e.target.value)}
            />
          </Card>
        </div>

        <aside className="flex flex-col gap-6 xl:sticky xl:top-6 xl:self-start">
          <section className="surface overflow-hidden" aria-labelledby="hard-heading">
            <div className="matrix border-b bg-sunken/60 px-5 py-4">
              <h3 id="hard-heading" className="flex items-center gap-2 text-base font-semibold">
                <Lock className="size-4 text-signal-ink" aria-hidden /> Hard guardrails
              </h3>
              <p className="mt-0.5 text-sm text-muted-foreground">Always on, at every autonomy level. Not editable.</p>
            </div>
            <ul className="flex flex-col gap-2.5 p-5 text-sm">
              {hard.map((rule) => (
                <li key={rule} className="flex gap-2.5">
                  <Lock className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" aria-hidden />
                  {rule}
                </li>
              ))}
            </ul>
          </section>
        </aside>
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
                placeholder="Reason for the change (audit trail)"
                aria-label="Change note"
                className="sm:flex-1"
              />
              <div className="flex gap-2">
                <Button
                  variant="ghost"
                  onClick={() => {
                    setDraft(initial);
                    setTokens(String(initial.budgets.run_token_budget));
                    setCost(String(initial.budgets.run_cost_budget_usd));
                    setActions(String(initial.budgets.max_actions_per_run ?? 5));
                  }}
                >
                  Discard
                </Button>
                <Button onClick={save} disabled={!valid || update.isPending}>
                  {update.isPending ? <LoaderCircle className="animate-spin" /> : <Save />}
                  Save as v{current.version + 1}
                </Button>
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </>
  );
}
