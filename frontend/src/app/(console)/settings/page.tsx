"use client";

import { Check, Copy, KeyRound, Link2, LoaderCircle, Send, Trash2 } from "lucide-react";
import { type FormEvent, type ReactNode, useEffect, useState } from "react";
import { toast } from "sonner";

import { Page, PageHeader } from "@/components/page/page";
import { ThemeSwitch } from "@/components/shell/theme-switch";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  useAuthState,
  useCreateLinkCode,
  useCredentials,
  useDeleteCredential,
  useDeleteTelegramLink,
  useSetCredential,
  useSettingsInfo,
  useTelegramLinks,
} from "@/lib/api/queries";
import type { Credential, LinkCode, ServiceStatus } from "@/lib/api/types";
import { formatDateTime, formatInt, timeAgo } from "@/lib/format";
import { cn } from "@/lib/utils";

const CREDENTIAL_LABELS: Record<string, { label: string; hint: string }> = {
  anthropic_api_key: { label: "Anthropic", hint: "Used when LLM_PROVIDER=anthropic" },
  openai_compat_api_key: {
    label: "OpenAI-compatible endpoint",
    hint: "Groq, Gemini, Mistral, OpenRouter… (LLM_PROVIDER=openai_compatible)",
  },
  tavily_api_key: { label: "Tavily", hint: "Web search (SEARCH_PROVIDER=tavily)" },
  firecrawl_api_key: { label: "Firecrawl", hint: "Page extraction (EXTRACT_PROVIDER=firecrawl)" },
  voyage_api_key: { label: "Voyage AI", hint: "Embeddings (EMBEDDING_PROVIDER=voyage)" },
};

const SERVICE_TINT: Record<ServiceStatus["status"], string> = {
  ok: "bg-verified",
  degraded: "bg-unverifiable",
  down: "bg-contradicted",
  not_configured: "bg-muted-foreground",
};

function Section({
  id,
  title,
  description,
  children,
}: {
  id: string;
  title: string;
  description: string;
  children: ReactNode;
}) {
  return (
    <section
      aria-labelledby={id}
      className="grid gap-5 border-t py-8 first:border-t-0 first:pt-0 lg:grid-cols-[260px_minmax(0,1fr)]"
    >
      <div>
        <h2 id={id} className="display text-xl font-medium">
          {title}
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">{description}</p>
      </div>
      <div className="min-w-0">{children}</div>
    </section>
  );
}

function Row({ label, children, mono = false }: { label: string; children: ReactNode; mono?: boolean }) {
  return (
    <div className="flex items-baseline justify-between gap-4 border-b py-2.5 text-sm last:border-b-0">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className={cn("min-w-0 truncate text-right", mono && "font-mono text-[13px]")}>{children}</dd>
    </div>
  );
}

export default function SettingsPage() {
  const info = useSettingsInfo();
  const auth = useAuthState();
  const s = info.data;

  return (
    <Page>
      <PageHeader
        eyebrow="Console"
        title="Settings"
        description="Providers, keys, Telegram and the health of this deployment."
      />

      <Section
        id="env"
        title="Environment"
        description="Which deployment profile is active and whether its services answer."
      >
        {!s ? (
          <Skeleton className="h-40 rounded-2xl" />
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            <div className="surface p-5">
              <p className="eyebrow">Profile</p>
              <p className="display mt-1 text-3xl capitalize">{s.app_env}</p>
              <p className="mt-1 text-sm text-muted-foreground">
                {s.app_env_source === "explicit"
                  ? "Set by APP_ENV."
                  : s.app_env_source === "codespaces"
                    ? "Detected from CODESPACES=true."
                    : "Default (no APP_ENV, not in Codespaces)."}
              </p>
            </div>
            <ul className="surface flex flex-col p-2" aria-label="Service status">
              {s.services.map((svc) => (
                <li key={svc.name} className="flex items-center gap-3 rounded-lg px-3 py-2">
                  <span
                    aria-hidden
                    className={cn(
                      "size-2 rounded-full",
                      SERVICE_TINT[svc.status],
                      svc.status === "ok" && "animate-signal-pulse text-verified",
                    )}
                  />
                  <span className="text-sm font-medium capitalize">{svc.name.replace(/_/g, " ")}</span>
                  <span className="ml-auto truncate text-xs text-muted-foreground" title={svc.detail}>
                    <span className="sr-only">{svc.status.replace("_", " ")}: </span>
                    {svc.detail}
                  </span>
                </li>
              ))}
              {Object.entries(s.circuit_breakers).map(([name, state]) => (
                <li key={name} className="flex items-center gap-3 rounded-lg px-3 py-2 text-xs text-muted-foreground">
                  <span className="font-mono">breaker · {name}</span>
                  <span
                    className={cn(
                      "ml-auto rounded px-1.5 font-mono",
                      state === "closed" ? "tint-verified" : "tint-contradicted",
                    )}
                  >
                    {state}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </Section>

      <Section
        id="providers"
        title="Models & providers"
        description="Set by environment variables. Verification can use a stronger model than research."
      >
        {!s ? (
          <Skeleton className="h-56 rounded-2xl" />
        ) : (
          <dl className="surface px-5 py-2">
            <Row label="LLM provider" mono>
              {s.llm_provider}
            </Row>
            <Row label="Research model" mono>
              {s.research_model || "—"}
            </Row>
            <Row label="Verifier model" mono>
              {s.verifier_model || "—"}
            </Row>
            <Row label="Agent model" mono>
              {s.agent_model || "—"}
            </Row>
            <Row label="Embeddings" mono>{`${s.embedding_provider} · ${s.embedding_model}`}</Row>
            <Row label="Search" mono>
              {s.search_provider}
            </Row>
            <Row label="Extraction" mono>
              {s.extract_provider}
            </Row>
            <Row label="YouTube transcripts">{s.youtube_transcripts ? "On" : "Off"}</Row>
          </dl>
        )}
      </Section>

      <Section
        id="keys"
        title="API keys"
        description="Stored encrypted. Write-only: once saved, only the last four characters are ever shown."
      >
        <CredentialList />
      </Section>

      <Section
        id="telegram"
        title="Telegram"
        description="Talk to agents, approve actions and send them to study from your phone."
      >
        {s ? (
          <TelegramPanel
            mode={s.telegram.mode}
            enabled={s.telegram.enabled}
            botUsername={s.telegram.bot_username}
            webhookUrl={s.telegram.webhook_url}
          />
        ) : (
          <Skeleton className="h-40 rounded-2xl" />
        )}
      </Section>

      <Section
        id="limits"
        title="Budgets & research limits"
        description="Defaults for new runs. Per-agent budgets are set in each agent’s guardrails."
      >
        {s && (
          <div className="surface grid gap-x-8 px-5 py-2 sm:grid-cols-2">
            <dl>
              <Row label="Task token budget" mono>
                {formatInt(s.budgets.run_token_budget ?? 0)}
              </Row>
              <Row label="Task cost budget" mono>
                ${s.budgets.run_cost_budget_usd}
              </Row>
              <Row label="Research token budget" mono>
                {formatInt(s.budgets.research_token_budget ?? 0)}
              </Row>
              <Row label="Research cost budget" mono>
                ${s.budgets.research_cost_budget_usd}
              </Row>
            </dl>
            <dl>
              <Row label="Coverage passes" mono>
                {s.research_limits.max_coverage_loops}
              </Row>
              <Row label="Coverage target" mono>
                {Math.round((s.research_limits.coverage_threshold ?? 0) * 100)}%
              </Row>
              <Row label="Domains per plan" mono>
                {s.research_limits.max_domains}
              </Row>
              <Row label="Revise loops" mono>
                {s.research_limits.verify_max_revise_loops}
              </Row>
            </dl>
          </div>
        )}
      </Section>

      <Section id="account" title="Account" description="The owner of this console.">
        <div className="surface flex flex-wrap items-center gap-4 p-5">
          <div className="min-w-0 flex-1">
            <p className="font-medium">{auth.data?.user?.display_name}</p>
            <p className="text-sm text-muted-foreground">{auth.data?.user?.email}</p>
          </div>
          <ThemeSwitch />
        </div>
      </Section>
    </Page>
  );
}

function CredentialList() {
  const credentials = useCredentials();
  if (!credentials.data) return <Skeleton className="h-64 rounded-2xl" />;
  return (
    <ul className="surface divide-y">
      {credentials.data.map((credential) => (
        <CredentialRow key={credential.name} credential={credential} />
      ))}
    </ul>
  );
}

function CredentialRow({ credential }: { credential: Credential }) {
  const [value, setValue] = useState("");
  const [editing, setEditing] = useState(false);
  const setCredential = useSetCredential();
  const remove = useDeleteCredential();
  const meta = CREDENTIAL_LABELS[credential.name] ?? { label: credential.name, hint: "" };
  const inputId = `cred-${credential.name}`;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setCredential.mutate(
      { name: credential.name, value: value.trim() },
      {
        onSuccess: () => {
          toast.success(`${meta.label} key saved`);
          setValue("");
          setEditing(false);
        },
      },
    );
  };

  return (
    <li className="flex flex-col gap-3 p-4">
      <div className="flex flex-wrap items-center gap-3">
        <span
          className={cn(
            "grid size-8 place-items-center rounded-lg",
            credential.configured ? "tint-verified" : "tint-muted",
          )}
        >
          <KeyRound className="size-4" aria-hidden />
        </span>
        <div className="min-w-0 flex-1">
          <label htmlFor={inputId} className="text-sm font-medium">
            {meta.label}
          </label>
          <p className="text-xs text-muted-foreground">{meta.hint}</p>
        </div>
        {credential.configured ? (
          <span className="font-mono text-xs text-muted-foreground">
            ••••{credential.last4} ·{" "}
            {credential.source === "environment" ? "from environment" : `saved ${timeAgo(credential.updated_at)}`}
          </span>
        ) : (
          <span className="text-xs text-muted-foreground">Not set</span>
        )}
        {!editing && (
          <Button variant="outline" size="sm" onClick={() => setEditing(true)}>
            {credential.configured ? "Replace" : "Add key"}
          </Button>
        )}
        {credential.source === "database" && !editing && (
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label={`Remove ${meta.label} key`}
            onClick={() =>
              remove.mutate(credential.name, { onSuccess: () => toast.success(`${meta.label} key removed`) })
            }
          >
            <Trash2 />
          </Button>
        )}
      </div>
      {editing && (
        <form onSubmit={submit} className="flex flex-col gap-2 sm:flex-row">
          <Input
            id={inputId}
            type="password"
            autoComplete="off"
            spellCheck={false}
            value={value}
            onChange={(e) => setValue(e.target.value)}
            placeholder="Paste the key — it won’t be shown again"
            className="font-mono sm:flex-1"
            autoFocus
          />
          <div className="flex gap-2">
            <Button type="button" variant="ghost" onClick={() => setEditing(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={value.trim().length < 8 || setCredential.isPending}>
              {setCredential.isPending && <LoaderCircle className="animate-spin" />}
              Save key
            </Button>
          </div>
        </form>
      )}
    </li>
  );
}

function Countdown({ until }: { until: string }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  const seconds = Math.max(0, Math.round((new Date(until).getTime() - now) / 1000));
  return (
    <span className="font-mono tabular">
      {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, "0")}
    </span>
  );
}

function TelegramPanel({
  enabled,
  mode,
  botUsername,
  webhookUrl,
}: {
  enabled: boolean;
  mode: "polling" | "webhook";
  botUsername: string | null;
  webhookUrl: string | null;
}) {
  const links = useTelegramLinks();
  const createCode = useCreateLinkCode();
  const unlink = useDeleteTelegramLink();
  const [code, setCode] = useState<LinkCode | null>(null);
  const [copied, setCopied] = useState(false);

  if (!enabled) {
    return (
      <div className="surface p-5 text-sm">
        <p className="font-medium">Telegram is off</p>
        <p className="mt-1 text-muted-foreground">
          Create a bot with @BotFather, put its token in <code className="font-mono">TELEGRAM_BOT_TOKEN</code>, and
          restart the API. Local and Codespaces use polling; AWS uses a webhook with a secret token.
        </p>
      </div>
    );
  }

  const copy = async (text: string) => {
    await navigator.clipboard.writeText(text);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1500);
  };

  return (
    <div className="flex flex-col gap-4">
      <dl className="surface px-5 py-2">
        <Row label="Bot">{botUsername ? `@${botUsername}` : "—"}</Row>
        <Row label="Mode" mono>
          {mode}
        </Row>
        {mode === "webhook" && (
          <Row label="Webhook" mono>
            {webhookUrl ?? "—"}
          </Row>
        )}
      </dl>

      <div className="surface p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="text-sm font-medium">Link a chat</p>
            <p className="text-sm text-muted-foreground">
              Generate a one-time code, then send it to the bot. Only linked chats are accepted.
            </p>
          </div>
          <Button onClick={() => createCode.mutate(undefined, { onSuccess: setCode })} disabled={createCode.isPending}>
            {createCode.isPending ? <LoaderCircle className="animate-spin" /> : <Link2 />}
            Generate code
          </Button>
        </div>
        {code && (
          <div className="matrix mt-4 flex flex-col items-center gap-3 rounded-xl border bg-sunken/60 p-6 text-center">
            <p className="display text-4xl tracking-[0.25em]" aria-label={`Link code ${code.code.split("").join(" ")}`}>
              {code.code}
            </p>
            <p className="text-xs text-muted-foreground">
              Expires in <Countdown until={code.expires_at} /> · send{" "}
              <code className="font-mono">/link {code.code}</code> to the bot
            </p>
            <div className="flex flex-wrap justify-center gap-2">
              <Button variant="outline" size="sm" onClick={() => void copy(`/link ${code.code}`)}>
                {copied ? <Check /> : <Copy />} Copy command
              </Button>
              {code.deep_link && (
                <Button asChild size="sm">
                  <a href={code.deep_link} target="_blank" rel="noreferrer noopener">
                    <Send /> Open in Telegram
                  </a>
                </Button>
              )}
            </div>
          </div>
        )}
      </div>

      <ul className="surface divide-y" aria-label="Linked chats">
        {links.data?.length === 0 && <li className="p-4 text-sm text-muted-foreground">No chats linked yet.</li>}
        {links.data?.map((link) => (
          <li key={link.id} className="flex items-center gap-3 p-4">
            <Send className="size-4 text-muted-foreground" aria-hidden />
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium">{link.chat_title || `Chat ${link.chat_id}`}</p>
              <p className="font-mono text-[11px] text-muted-foreground">
                {link.chat_id} · linked {formatDateTime(link.linked_at)}
              </p>
            </div>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => unlink.mutate(link.id, { onSuccess: () => toast.success("Chat unlinked") })}
            >
              Unlink
            </Button>
          </li>
        ))}
      </ul>
    </div>
  );
}
