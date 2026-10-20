"use client";

import { FileArchive, LoaderCircle, Upload } from "lucide-react";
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
import { useImportAgent } from "@/lib/api/queries";

/** Re-create an agent from an exported bundle (.zip) or from persona.json + chunks.jsonl. */
export function ImportDialog() {
  const router = useRouter();
  const importAgent = useImportAgent();
  const [open, setOpen] = useState(false);
  const [bundle, setBundle] = useState<File | null>(null);
  const [persona, setPersona] = useState<File | null>(null);
  const [chunks, setChunks] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);

  const ready = Boolean(bundle || persona);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    importAgent.mutate(
      { bundle: bundle ?? undefined, persona: persona ?? undefined, chunks: chunks ?? undefined },
      {
        onSuccess: (result) => {
          setOpen(false);
          toast.success(`${result.name} imported`);
          router.push(`/agents/${result.agent_id}`);
        },
        onError: (e) => setError(e.message),
      },
    );
  };

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="outline" size="lg">
          <Upload data-icon="inline-start" />
          Import
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="display text-2xl font-medium">Import an agent</DialogTitle>
          <DialogDescription>
            Upload an Agent Factory export bundle, or its <code className="font-mono">persona.json</code> with the
            optional <code className="font-mono">chunks.jsonl</code>.
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="flex flex-col gap-4">
          <Field label="Export bundle" hint="The .zip downloaded from an agent’s Export button." optional>
            {(ids) => (
              <Input
                {...ids}
                type="file"
                accept=".zip,application/zip"
                onChange={(e) => setBundle(e.target.files?.[0] ?? null)}
              />
            )}
          </Field>
          <div className="flex items-center gap-3 text-xs text-muted-foreground">
            <span className="h-px flex-1 bg-border" /> or <span className="h-px flex-1 bg-border" />
          </div>
          <Field label="persona.json" optional>
            {(ids) => (
              <Input
                {...ids}
                type="file"
                accept=".json,application/json"
                disabled={Boolean(bundle)}
                onChange={(e) => setPersona(e.target.files?.[0] ?? null)}
              />
            )}
          </Field>
          <Field label="chunks.jsonl" optional>
            {(ids) => (
              <Input
                {...ids}
                type="file"
                accept=".jsonl"
                disabled={Boolean(bundle)}
                onChange={(e) => setChunks(e.target.files?.[0] ?? null)}
              />
            )}
          </Field>
          {error && (
            <p role="alert" className="tint-contradicted rounded-lg px-3 py-2 text-sm">
              {error}
            </p>
          )}
          <DialogFooter>
            <Button type="submit" disabled={!ready || importAgent.isPending}>
              {importAgent.isPending ? <LoaderCircle className="animate-spin" /> : <FileArchive />}
              Import agent
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
