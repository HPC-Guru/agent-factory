"use client";

import { BookOpenCheck, LoaderCircle, RefreshCw } from "lucide-react";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";
import { toast } from "sonner";

import { Field } from "@/components/form/field";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Segmented } from "@/components/ui/segmented";
import { useStudy } from "@/lib/api/queries";

type Mode = "topic" | "refresh";

/** Send the agent to study one topic, or to refresh everything it knows. */
export function StudyDialog({
  agentId,
  agentName,
  disabled,
  trigger,
}: {
  agentId: string;
  agentName: string;
  disabled?: boolean;
  trigger?: React.ReactNode;
}) {
  const router = useRouter();
  const study = useStudy(agentId);
  const [open, setOpen] = useState(false);
  const [mode, setMode] = useState<Mode>("topic");
  const [topic, setTopic] = useState("");

  const submit = (event: FormEvent) => {
    event.preventDefault();
    study.mutate(mode === "topic" ? topic.trim() : null, {
      onSuccess: () => {
        setOpen(false);
        setTopic("");
        toast.success(
          mode === "topic" ? `${agentName} is studying “${topic.trim()}”` : `${agentName} started a full refresh`,
          {
            description: "It pauses at the next safe checkpoint, studies, then resumes on the new persona version.",
          },
        );
        router.push(`/agents/${agentId}/education`);
      },
    });
  };

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        {trigger ?? (
          <Button variant="outline" disabled={disabled}>
            <BookOpenCheck data-icon="inline-start" />
            Study
          </Button>
        )}
      </DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="display text-2xl font-medium">Send {agentName} to study</DialogTitle>
          <DialogDescription>
            New sources are researched, verified and added to its knowledge, then a new persona version is published.
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="flex flex-col gap-4">
          <Segmented<Mode>
            label="Study mode"
            value={mode}
            onChange={setMode}
            className="self-start"
            options={[
              { value: "topic", label: "📚 Study a topic" },
              { value: "refresh", label: "🔄 Full refresh" },
            ]}
          />
          {mode === "topic" ? (
            <Field label="Topic" hint="Be specific: a standard, a procedure, a tool, a regulation.">
              {(ids) => (
                <Input
                  {...ids}
                  autoFocus
                  value={topic}
                  maxLength={500}
                  placeholder="e.g. Year-end close checklist for small businesses"
                  onChange={(e) => setTopic(e.target.value)}
                />
              )}
            </Field>
          ) : (
            <p className="rounded-lg bg-muted px-3 py-2.5 text-sm text-muted-foreground">
              Re-researches every knowledge domain in its plan and replaces stale material. Takes longer than a topic.
            </p>
          )}
          <DialogFooter>
            <Button type="submit" disabled={study.isPending || (mode === "topic" && topic.trim().length < 3)}>
              {study.isPending ? (
                <LoaderCircle className="animate-spin" />
              ) : mode === "topic" ? (
                <BookOpenCheck />
              ) : (
                <RefreshCw />
              )}
              {mode === "topic" ? "Start studying" : "Start refresh"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
