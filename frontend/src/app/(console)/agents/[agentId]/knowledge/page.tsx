"use client";

import { BookOpenCheck, ChevronDown, ExternalLink, Search, Trash2 } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useDeferredValue, useState } from "react";
import { toast } from "sonner";

import { useAgentId } from "@/components/agent/agent-frame";
import { StudyDialog } from "@/components/agent/study-dialog";
import { Page } from "@/components/page/page";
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
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { useAgent, useDeleteSource, useKnowledgeSearch, useKnowledgeStats, useSources } from "@/lib/api/queries";
import type { Source, SourceType } from "@/lib/api/types";
import { SOURCE_TYPE_ORDER, SOURCE_TYPES } from "@/lib/domain";
import { ageInDays, formatDateTime, hostOf, pluralize, timeAgo } from "@/lib/format";
import { ease } from "@/lib/motion";
import { cn } from "@/lib/utils";

const PAGE_SIZE = 20;

function freshness(days: number | null): { label: string; tint: string; bar: string } {
  if (days === null) return { label: "—", tint: "tint-muted", bar: "bg-muted-foreground" };
  if (days <= 30) return { label: "Fresh", tint: "tint-verified", bar: "bg-verified" };
  if (days <= 90) return { label: "Ageing", tint: "tint-unverifiable", bar: "bg-unverifiable" };
  return { label: "Stale", tint: "tint-contradicted", bar: "bg-contradicted" };
}

export default function KnowledgePage() {
  const agentId = useAgentId();
  const agent = useAgent(agentId);
  const stats = useKnowledgeStats(agentId);
  const [query, setQuery] = useState("");
  const deferred = useDeferredValue(query.trim());
  const search = useKnowledgeSearch(agentId, deferred);
  const [domain, setDomain] = useState<string>("all");
  const [type, setType] = useState<SourceType | "all">("all");
  const [filterText, setFilterText] = useState("");
  const deferredFilter = useDeferredValue(filterText.trim());
  const [page, setPage] = useState(0);
  const sources = useSources(agentId, {
    q: deferredFilter || undefined,
    domain: domain === "all" ? undefined : domain,
    source_type: type === "all" ? undefined : type,
    limit: PAGE_SIZE,
    offset: page * PAGE_SIZE,
  });
  const s = stats.data;
  const totalPages = Math.max(1, Math.ceil((sources.data?.total ?? 0) / PAGE_SIZE));
  const domainNames = Object.fromEntries((s?.by_domain ?? []).map((d) => [d.domain_key, d.name])) as Record<
    string,
    string
  >;

  return (
    <Page wide>
      <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="display text-2xl font-medium">Knowledge library</h2>
          <p className="text-sm text-muted-foreground">
            Everything it learned, where it came from, and how fresh it is.
          </p>
        </div>
        {agent.data && agent.data.persona_version > 0 && (
          <StudyDialog
            agentId={agentId}
            agentName={agent.data.name}
            disabled={agent.data.status === "studying"}
            trigger={
              <Button disabled={agent.data.status === "studying"}>
                <BookOpenCheck data-icon="inline-start" /> Study / refresh
              </Button>
            }
          />
        )}
      </div>

      {!s ? (
        <Skeleton className="h-48 rounded-2xl" />
      ) : (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_360px]">
          <section className="surface overflow-hidden" aria-labelledby="domains-heading">
            <div className="grid grid-cols-2 gap-px border-b bg-border sm:grid-cols-4">
              {[
                { label: "Sources", value: s.total_sources },
                { label: "Passages", value: s.total_chunks },
                { label: "Cited claims", value: s.claims },
                { label: "Newest", value: s.newest ? timeAgo(s.newest) : "—" },
              ].map((stat) => (
                <div key={stat.label} className="bg-card px-5 py-4">
                  <p className="eyebrow">{stat.label}</p>
                  <p
                    className={cn(
                      "display mt-1 tabular",
                      typeof stat.value === "number" ? "text-2xl" : "text-lg leading-8",
                    )}
                  >
                    {typeof stat.value === "number" ? stat.value.toLocaleString() : stat.value}
                  </p>
                </div>
              ))}
            </div>
            <div className="p-5">
              <h3 id="domains-heading" className="eyebrow mb-3">
                By knowledge domain
              </h3>
              <ul className="flex flex-col gap-3">
                {s.by_domain.map((d) => {
                  const days = ageInDays(d.newest);
                  const f = freshness(days);
                  const share = s.total_chunks ? d.chunks / s.total_chunks : 0;
                  return (
                    <li
                      key={d.domain_key}
                      className="grid items-center gap-x-4 gap-y-1 sm:grid-cols-[minmax(0,1fr)_200px_auto]"
                    >
                      <button
                        type="button"
                        className="truncate text-left text-sm font-medium hover:underline"
                        onClick={() => {
                          setDomain(d.domain_key);
                          setPage(0);
                        }}
                      >
                        {d.name}
                      </button>
                      <div className="flex items-center gap-2">
                        <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-muted" aria-hidden>
                          <motion.div
                            className={cn("h-full rounded-full", f.bar)}
                            initial={{ width: 0 }}
                            animate={{ width: `${Math.max(4, share * 100)}%` }}
                            transition={{ duration: 0.8, ease: ease.outExpo }}
                          />
                        </div>
                        <span className="w-24 text-right font-mono text-[11px] text-muted-foreground tabular">
                          {d.sources} src · {d.chunks} psg
                        </span>
                      </div>
                      <span
                        className={cn(
                          "justify-self-start rounded-full px-2 py-0.5 text-[11px] font-medium sm:justify-self-end",
                          f.tint,
                        )}
                        title={d.newest ? `Newest source ${formatDateTime(d.newest)}` : undefined}
                      >
                        {f.label}
                        {days !== null && <span className="font-mono"> · {days}d</span>}
                      </span>
                    </li>
                  );
                })}
              </ul>
              <div className="mt-5 flex flex-wrap gap-2">
                {Object.entries(s.by_type).map(([t, n]) => {
                  const meta = SOURCE_TYPES[t as SourceType];
                  const Icon = meta?.icon;
                  return (
                    <span key={t} className="inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs">
                      {Icon && <Icon className="size-3 text-muted-foreground" aria-hidden />}
                      {meta?.label ?? t} <span className="font-mono text-muted-foreground">{n}</span>
                    </span>
                  );
                })}
              </div>
            </div>
          </section>

          <section className="surface p-5" aria-labelledby="ask-heading">
            <h3 id="ask-heading" className="eyebrow mb-3">
              Ask its memory
            </h3>
            <div className="relative">
              <Search
                className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground"
                aria-hidden
              />
              <Input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Semantic search over learned passages"
                aria-label="Search learned passages"
                className="pl-9"
              />
            </div>
            <ol className="mt-4 flex max-h-[420px] flex-col gap-2.5 overflow-y-auto" aria-live="polite">
              {deferred.length >= 2 && search.data?.length === 0 && (
                <li className="text-sm text-muted-foreground">No passages match.</li>
              )}
              {deferred.length < 2 && (
                <li className="text-sm text-muted-foreground">Results rank passages by meaning, not keywords.</li>
              )}
              {search.data?.map((hit, i) => (
                <li key={`${hit.source_id}-${i}`} className="rounded-lg border bg-sunken/40 p-3">
                  <p className="line-clamp-4 text-sm">{hit.text}</p>
                  <a
                    href={hit.url}
                    target="_blank"
                    rel="noreferrer noopener"
                    className="mt-1.5 flex items-center gap-1 font-mono text-[11px] text-muted-foreground hover:text-foreground"
                  >
                    <span className="text-signal-ink">{Math.round(hit.score * 100)}%</span> · {hostOf(hit.url)}
                    <ExternalLink className="size-3" aria-hidden />
                  </a>
                </li>
              ))}
            </ol>
          </section>
        </div>
      )}

      <section className="mt-8" aria-labelledby="sources-heading">
        <div className="mb-4 flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
          <h3 id="sources-heading" className="display text-xl font-medium">
            Sources{" "}
            {sources.data && <span className="font-mono text-sm text-muted-foreground">({sources.data.total})</span>}
          </h3>
          <div className="flex flex-wrap gap-2">
            <Input
              value={filterText}
              onChange={(e) => {
                setFilterText(e.target.value);
                setPage(0);
              }}
              placeholder="Filter by title or URL"
              aria-label="Filter sources"
              className="w-56"
            />
            <Select
              value={domain}
              onValueChange={(v) => {
                setDomain(v);
                setPage(0);
              }}
            >
              <SelectTrigger className="w-48" aria-label="Domain">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All domains</SelectItem>
                {(s?.by_domain ?? []).map((d) => (
                  <SelectItem key={d.domain_key} value={d.domain_key}>
                    {d.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Select
              value={type}
              onValueChange={(v) => {
                setType(v as SourceType | "all");
                setPage(0);
              }}
            >
              <SelectTrigger className="w-40" aria-label="Source type">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All types</SelectItem>
                {SOURCE_TYPE_ORDER.map((t) => (
                  <SelectItem key={t} value={t}>
                    {SOURCE_TYPES[t].label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        </div>

        {!sources.data ? (
          <div className="flex flex-col gap-2">
            {Array.from({ length: 6 }, (_, i) => (
              <Skeleton key={i} className="h-16 rounded-xl" />
            ))}
          </div>
        ) : sources.data.items.length === 0 ? (
          <p className="rounded-xl border border-dashed py-12 text-center text-sm text-muted-foreground">
            No sources match these filters.
          </p>
        ) : (
          <ul className={cn("flex flex-col gap-2 transition-opacity", sources.isPlaceholderData && "opacity-60")}>
            {sources.data.items.map((source) => (
              <SourceRow
                key={source.id}
                agentId={agentId}
                source={source}
                domainName={domainNames[source.domain_key] ?? source.domain_key}
              />
            ))}
          </ul>
        )}

        {sources.data && totalPages > 1 && (
          <nav aria-label="Source pages" className="mt-4 flex items-center justify-between">
            <Button variant="outline" size="sm" disabled={page === 0} onClick={() => setPage((p) => p - 1)}>
              Previous
            </Button>
            <span className="font-mono text-xs text-muted-foreground">
              Page {page + 1} of {totalPages}
            </span>
            <Button variant="outline" size="sm" disabled={page + 1 >= totalPages} onClick={() => setPage((p) => p + 1)}>
              Next
            </Button>
          </nav>
        )}
      </section>
    </Page>
  );
}

function SourceRow({ agentId, source, domainName }: { agentId: string; source: Source; domainName: string }) {
  const [open, setOpen] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const remove = useDeleteSource(agentId);
  const meta = SOURCE_TYPES[source.source_type];
  const Icon = meta.icon;
  const f = freshness(ageInDays(source.retrieved_at));

  return (
    <li className="overflow-hidden rounded-xl border bg-card">
      <div className="flex items-start gap-3 p-3.5">
        <span className="tint-signal grid size-8 shrink-0 place-items-center rounded-lg">
          <Icon className="size-4" aria-hidden />
        </span>
        <div className="min-w-0 flex-1">
          <a
            href={source.url}
            target="_blank"
            rel="noreferrer noopener"
            className="line-clamp-1 text-sm font-medium hover:underline"
          >
            {source.title || hostOf(source.url)}
          </a>
          <p className="mt-0.5 flex flex-wrap gap-x-2 font-mono text-[11px] text-muted-foreground">
            <span>{hostOf(source.url)}</span>
            <span aria-hidden>·</span>
            <span>{domainName}</span>
            <span aria-hidden>·</span>
            <span>{pluralize(source.chunk_count, "passage")}</span>
            {source.citation_id && (
              <>
                <span aria-hidden>·</span>
                <span className="text-signal-ink">cited as {source.citation_id}</span>
              </>
            )}
          </p>
        </div>
        <span
          className={cn("hidden rounded-full px-2 py-0.5 text-[11px] font-medium sm:inline", f.tint)}
          title={formatDateTime(source.retrieved_at)}
        >
          {timeAgo(source.retrieved_at)}
        </span>
        <Button
          variant="ghost"
          size="icon-sm"
          aria-expanded={open}
          aria-label={open ? "Hide details" : "Show details"}
          onClick={() => setOpen((o) => !o)}
        >
          <ChevronDown className={cn("transition-transform", open && "rotate-180")} />
        </Button>
        <Button variant="ghost" size="icon-sm" aria-label={`Delete ${source.title}`} onClick={() => setConfirm(true)}>
          <Trash2 />
        </Button>
      </div>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.3, ease: ease.outExpo }}
            className="overflow-hidden border-t bg-sunken/40"
          >
            <div className="flex flex-col gap-3 p-4 text-sm">
              {source.summary && <p>{source.summary}</p>}
              {source.excerpts.length > 0 && (
                <ul className="flex flex-col gap-1.5">
                  {source.excerpts.map((e, i) => (
                    <li key={i} className="border-l-2 border-signal/50 pl-3 text-muted-foreground">
                      “{e}”
                    </li>
                  ))}
                </ul>
              )}
              <p className="font-mono text-[11px] text-muted-foreground">
                Retrieved {formatDateTime(source.retrieved_at)}
              </p>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
      <AlertDialog open={confirm} onOpenChange={setConfirm}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Forget this source?</AlertDialogTitle>
            <AlertDialogDescription>
              Its {pluralize(source.chunk_count, "passage")} leave the knowledge base, so it no longer serves as
              evidence. Persona claims that cite it are not changed — remove them in the Persona editor if they should
              go too.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              onClick={() => remove.mutate(source.id, { onSuccess: () => toast.success("Source removed") })}
            >
              Delete source
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </li>
  );
}
