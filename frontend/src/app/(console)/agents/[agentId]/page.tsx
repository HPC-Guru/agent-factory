"use client";

import { useQueryClient } from "@tanstack/react-query";
import { ArrowUp, CirclePause, LoaderCircle, MessageSquarePlus, Radar } from "lucide-react";
import Link from "next/link";
import { type FormEvent, type KeyboardEvent, useEffect, useMemo, useRef, useState } from "react";

import { AgentSeal } from "@/components/agent/agent-seal";
import { useAgentId } from "@/components/agent/agent-frame";
import { Notice } from "@/components/page/page";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { ApprovalCard } from "@/components/workspace/approval-card";
import { AssistantMessage, PendingAnswer, UserMessage } from "@/components/workspace/message-view";
import { TaskSteps } from "@/components/workspace/task-steps";
import { useEventStream } from "@/hooks/use-event-stream";
import {
  ACTIVE_TASK_STATUSES,
  keys,
  useAgent,
  useApprovals,
  useConversations,
  useMessages,
  useSendMessage,
  useTaskRun,
} from "@/lib/api/queries";
import { stepsOf, type TaskRun, type TaskStep } from "@/lib/api/types";
import type { StreamEvent } from "@/lib/events";
import { formatUsd, pluralize, timeAgo } from "@/lib/format";
import { cn } from "@/lib/utils";

const ACTIVE = ACTIVE_TASK_STATUSES;

export default function WorkspacePage() {
  const agentId = useAgentId();
  const qc = useQueryClient();
  const agent = useAgent(agentId);
  const conversations = useConversations(agentId);
  const approvals = useApprovals("pending");
  const send = useSendMessage(agentId);

  const [pinnedConversation, setPinnedConversation] = useState<string | null | undefined>(undefined);
  const conversationId = pinnedConversation === undefined ? (conversations.data?.[0]?.id ?? null) : pinnedConversation;
  const messages = useMessages(conversationId);

  const activeTaskId = useMemo(() => {
    const pending = [...(messages.data ?? [])]
      .reverse()
      .find((m) => m.role === "user" && m.task_status && ACTIVE.has(m.task_status));
    return pending?.task_run_id ?? null;
  }, [messages.data]);
  const lastAnswerRun = useMemo(
    () =>
      [...(messages.data ?? [])].reverse().find((m) => m.role === "assistant" && m.task_run_id)?.task_run_id ?? null,
    [messages.data],
  );
  const [pinnedRun, setPinnedRun] = useState<string | null>(null);
  const traceRunId = pinnedRun ?? activeTaskId ?? lastAnswerRun;
  const trace = useTaskRun(traceRunId);
  const activeRun = useTaskRun(activeTaskId);

  useEventStream(`/api/agents/${agentId}/events`, (event: StreamEvent) => {
    if (!event.run_id) return;
    const runKey = keys.taskRun(event.run_id);
    if (event.type === "task.step") {
      qc.setQueryData<TaskRun>(runKey, (run) =>
        run
          ? { ...run, status: "running", steps: [...run.steps, event.payload as unknown as TaskRun["steps"][number]] }
          : run,
      );
    }
    if (
      event.type === "task.completed" ||
      event.type === "task.failed" ||
      event.type === "budget.exceeded" ||
      event.type === "task.approval_required"
    ) {
      void qc.invalidateQueries({ queryKey: runKey });
      if (conversationId) void qc.invalidateQueries({ queryKey: keys.messages(conversationId) });
      void qc.invalidateQueries({ queryKey: ["approvals"] });
    }
  });

  const agentApprovals = (approvals.data ?? []).filter((a) => a.agent_id === agentId);
  const a = agent.data;

  if (!a || conversations.isPending) {
    return (
      <div className="mx-auto grid max-w-[1440px] gap-6 px-4 py-6 sm:px-6 lg:grid-cols-[minmax(0,1fr)_340px] lg:px-10">
        <Skeleton className="h-[560px] rounded-2xl" />
        <Skeleton className="h-[560px] rounded-2xl" />
      </div>
    );
  }

  if (a.persona_version === 0) {
    return (
      <div className="mx-auto max-w-2xl px-6 py-16">
        <Notice
          icon={<Radar className="size-5" />}
          title={`${a.name} is still studying`}
          action={
            <Button asChild>
              <Link href={`/agents/${agentId}/education`}>Watch its education</Link>
            </Button>
          }
        >
          It can take tasks once its first persona is published.
        </Notice>
      </div>
    );
  }

  const activeSteps = stepsOf(activeRun.data ?? ({ steps: [] } as unknown as TaskRun));
  const pendingStep: TaskStep | null = activeSteps.at(-1) ?? null;
  const thread = messages.data ?? [];
  const optimistic = send.isPending ? send.variables?.content : null;

  return (
    <div className="mx-auto grid w-full max-w-[1440px] gap-6 px-4 py-6 sm:px-6 lg:grid-cols-[minmax(0,1fr)_340px] lg:px-10">
      <section aria-label="Conversation" className="flex min-h-[calc(100dvh-15rem)] min-w-0 flex-col">
        <div className="mb-4 flex items-center gap-2">
          {conversations.data && conversations.data.length > 0 && (
            <Select
              value={conversationId ?? "new"}
              onValueChange={(value) => {
                setPinnedConversation(value === "new" ? null : value);
                setPinnedRun(null);
              }}
            >
              <SelectTrigger className="w-full max-w-sm" aria-label="Conversation">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="new">New conversation</SelectItem>
                {conversations.data.map((c) => (
                  <SelectItem key={c.id} value={c.id}>
                    {c.title || "Untitled"} · {c.channel === "telegram" ? "Telegram · " : ""}
                    {timeAgo(c.updated_at)}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          )}
          <Button
            variant="ghost"
            onClick={() => {
              setPinnedConversation(null);
              setPinnedRun(null);
            }}
            disabled={conversationId === null}
          >
            <MessageSquarePlus data-icon="inline-start" />
            New
          </Button>
        </div>

        {a.paused && (
          <div className="tint-muted mb-4 flex items-center gap-2 rounded-xl px-4 py-2.5 text-sm">
            <CirclePause className="size-4" aria-hidden />
            {a.name} is paused. New tasks wait at the first checkpoint until you resume.
          </div>
        )}

        <div className="flex-1">
          {thread.length === 0 && !optimistic ? (
            <EmptyThread
              name={a.name}
              avatar={a.avatar}
              roleSummary={a.role_summary}
              suggestions={a.research_plan?.core_tasks ?? []}
              onPick={(text) => send.mutate({ content: text, conversation_id: conversationId })}
            />
          ) : (
            <ol className="flex flex-col gap-5 pb-6" aria-label="Messages">
              {thread.map((message) =>
                message.role === "user" ? (
                  <UserMessage key={message.id} message={message} />
                ) : (
                  <AssistantMessage
                    key={message.id}
                    message={message}
                    agentName={a.name}
                    avatar={a.avatar}
                    selected={message.task_run_id === traceRunId}
                    onSelectRun={setPinnedRun}
                  />
                ),
              )}
              {optimistic && (
                <li className="flex justify-end opacity-70">
                  <div className="max-w-[85%] rounded-2xl rounded-br-md bg-foreground px-4 py-2.5 text-[15px] whitespace-pre-wrap text-background">
                    {optimistic}
                  </div>
                </li>
              )}
              {(activeTaskId || optimistic) && (
                <PendingAnswer
                  agentName={a.name}
                  avatar={a.avatar}
                  step={pendingStep}
                  status={activeRun.data?.status ?? null}
                />
              )}
            </ol>
          )}
        </div>

        <Composer
          disabled={send.isPending}
          busy={Boolean(activeTaskId)}
          agentName={a.name}
          onSend={(content) =>
            send.mutate(
              { content, conversation_id: conversationId },
              {
                onSuccess: (result) => {
                  setPinnedConversation(result.conversation_id);
                  setPinnedRun(null);
                },
              },
            )
          }
        />
      </section>

      <aside className="flex flex-col gap-5 lg:sticky lg:top-6 lg:self-start" aria-label="Task inspector">
        {agentApprovals.map((approval) => (
          <ApprovalCard key={approval.id} approval={approval} />
        ))}
        <div className="surface p-5">
          <div className="mb-4 flex items-baseline justify-between gap-2">
            <p className="eyebrow">Task trace</p>
            {trace.data && (
              <span
                className={cn(
                  "rounded-full px-2 py-0.5 text-[11px] font-medium capitalize",
                  ACTIVE.has(trace.data.status)
                    ? "tint-signal"
                    : trace.data.status === "completed"
                      ? "tint-verified"
                      : "tint-contradicted",
                )}
              >
                {trace.data.status.replace(/_/g, " ")}
              </span>
            )}
          </div>
          {!traceRunId && (
            <p className="text-sm text-muted-foreground">Each task’s graph steps appear here as it runs.</p>
          )}
          {trace.data && (
            <>
              <p className="mb-4 line-clamp-3 text-sm">{trace.data.input}</p>
              <TaskSteps steps={stepsOf(trace.data)} live={ACTIVE.has(trace.data.status)} />
              <dl className="mt-5 grid grid-cols-2 gap-px overflow-hidden rounded-lg border bg-border text-center">
                <div className="bg-sunken/60 px-2 py-2">
                  <dt className="eyebrow !text-[10px]">Tokens</dt>
                  <dd className="font-mono text-sm tabular">{trace.data.tokens_used.toLocaleString()}</dd>
                </div>
                <div className="bg-sunken/60 px-2 py-2">
                  <dt className="eyebrow !text-[10px]">Cost</dt>
                  <dd className="font-mono text-sm tabular">{formatUsd(trace.data.cost_usd)}</dd>
                </div>
              </dl>
              {trace.data.error && (
                <p role="alert" className="tint-contradicted mt-3 rounded-lg px-3 py-2 text-xs">
                  {trace.data.error}
                </p>
              )}
            </>
          )}
        </div>
        <div className="surface p-5 text-sm">
          <p className="eyebrow mb-3">On duty with</p>
          <p>
            {pluralize(a.knowledge.sources, "source")} · {pluralize(a.knowledge.chunks, "passage")} · persona v
            {a.persona_version}
          </p>
          <p className="mt-1 text-muted-foreground">
            Every answer is checked against its knowledge first, then the live web.
          </p>
        </div>
      </aside>
    </div>
  );
}

function EmptyThread({
  name,
  avatar,
  roleSummary,
  suggestions,
  onPick,
}: {
  name: string;
  avatar: Parameters<typeof AgentSeal>[0]["avatar"];
  roleSummary: string;
  suggestions: string[];
  onPick: (text: string) => void;
}) {
  return (
    <div className="matrix flex flex-col items-center rounded-3xl border bg-sunken/40 px-6 py-14 text-center">
      <AgentSeal avatar={avatar} name={name} size="xl" />
      <h2 className="display mt-5 text-3xl font-medium">What should {name} work on?</h2>
      {roleSummary && <p className="mt-2 max-w-lg text-sm text-muted-foreground">{roleSummary}</p>}
      {suggestions.length > 0 && (
        <ul className="mt-7 flex max-w-2xl flex-wrap justify-center gap-2">
          {suggestions.slice(0, 4).map((task) => (
            <li key={task}>
              <button
                type="button"
                onClick={() =>
                  onPick(`Help me with this: ${task}. Walk me through how you'd do it and what to watch for.`)
                }
                className="rounded-full border bg-card px-3.5 py-2 text-sm transition-colors hover:border-signal"
              >
                {task}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Composer({
  onSend,
  disabled,
  busy,
  agentName,
}: {
  onSend: (content: string) => void;
  disabled: boolean;
  busy: boolean;
  agentName: string;
}) {
  const [text, setText] = useState("");
  const ref = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 240)}px`;
  }, [text]);

  const submit = (event?: FormEvent) => {
    event?.preventDefault();
    const content = text.trim();
    if (!content || disabled) return;
    onSend(content);
    setText("");
  };

  const onKey = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      submit();
    }
  };

  return (
    <form onSubmit={submit} className="sticky bottom-4 mt-2">
      <div className="surface flex items-end gap-2 p-2 focus-within:ring-2 focus-within:ring-ring/40">
        <label htmlFor="composer" className="sr-only">
          Message {agentName}
        </label>
        <Textarea
          id="composer"
          ref={ref}
          rows={1}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={onKey}
          placeholder={busy ? `${agentName} is working — you can queue another task` : `Give ${agentName} a task…`}
          className="max-h-60 min-h-10 flex-1 resize-none border-0 bg-transparent px-2.5 py-2 text-[15px] shadow-none focus-visible:ring-0 dark:bg-transparent"
        />
        <Button
          type="submit"
          size="icon-lg"
          aria-label="Send"
          disabled={!text.trim() || disabled}
          className="rounded-xl"
        >
          {disabled ? <LoaderCircle className="animate-spin" /> : <ArrowUp />}
        </Button>
      </div>
      <p className="mt-1.5 px-2 text-[11px] text-muted-foreground">Enter to send · Shift+Enter for a new line</p>
    </form>
  );
}
