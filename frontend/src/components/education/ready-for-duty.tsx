"use client";

import { ArrowRight, UserRound, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import { useEffect, useRef } from "react";

import { AgentSeal } from "@/components/agent/agent-seal";
import { BrandBadge } from "@/components/shell/brand";
import { Button } from "@/components/ui/button";
import { CountUp } from "@/components/ui/count-up";
import { useFocusTrap } from "@/hooks/use-focus-trap";
import type { AvatarSpec } from "@/lib/api/types";
import { ease, springs } from "@/lib/motion";

interface Props {
  open: boolean;
  onClose: () => void;
  agentId: string;
  name: string;
  avatar: AvatarSpec;
  stats: { sources: number; claims: number; gaps: number };
  personaVersion: number | null;
}

/**
 * The moment an agent finishes its education: the seal settles, rings radiate, and a
 * "Ready for Duty" stamp lands on the dossier. Dismiss with Escape or either action.
 */
export function ReadyForDuty({ open, onClose, agentId, name, avatar, stats, personaVersion }: Props) {
  const primary = useRef<HTMLAnchorElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  useFocusTrap(panel, open);

  useEffect(() => {
    if (!open) return undefined;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    const focus = window.setTimeout(() => primary.current?.focus(), 900);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.clearTimeout(focus);
    };
  }, [open, onClose]);

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          role="dialog"
          aria-modal="true"
          aria-labelledby="ready-title"
          className="fixed inset-0 z-50 grid place-items-center overflow-y-auto p-4"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0, transition: { duration: 0.25 } }}
        >
          <motion.div
            aria-hidden
            className="matrix absolute inset-0 bg-background/88 backdrop-blur-md"
            onClick={onClose}
          />

          <motion.div
            ref={panel}
            className="surface relative w-full max-w-lg overflow-hidden px-6 pt-12 pb-7 text-center sm:px-10"
            initial={{ y: 24, scale: 0.97, opacity: 0 }}
            animate={{ y: 0, scale: 1, opacity: 1 }}
            exit={{ y: 12, opacity: 0 }}
            transition={{ duration: 0.6, ease: ease.outExpo }}
          >
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label="Close"
              className="absolute top-3 right-3"
              onClick={onClose}
            >
              <X />
            </Button>

            <div className="relative mx-auto grid size-[160px] place-items-center">
              {[0, 1, 2].map((ring) => (
                <motion.span
                  key={ring}
                  aria-hidden
                  className="absolute inset-0 rounded-full border-2"
                  style={{ borderColor: `oklch(0.66 0.13 ${avatar.hue ?? 30})` }}
                  initial={{ scale: 0.7, opacity: 0 }}
                  animate={{ scale: [0.7, 1.9], opacity: [0.55, 0] }}
                  transition={{ delay: 0.35 + ring * 0.28, duration: 1.6, ease: ease.outExpo }}
                />
              ))}
              <motion.div
                initial={{ scale: 0.55, rotate: -40, opacity: 0 }}
                animate={{ scale: 1, rotate: 0, opacity: 1 }}
                transition={{ ...springs.settle, delay: 0.1 }}
              >
                <AgentSeal avatar={avatar} name={name} size="xl" />
              </motion.div>

              {/* The kit's neural-core micro badge, used as the stamp, with a laser-etched plate. */}
              <motion.div
                aria-hidden
                className="absolute -right-16 -bottom-4 flex items-center"
                initial={{ scale: 2.2, rotate: -24, opacity: 0 }}
                animate={{ scale: 1, rotate: -8, opacity: 1 }}
                transition={{ ...springs.stamp, delay: 0.95 }}
              >
                <BrandBadge size={46} className="relative z-10 shadow-[0_0_18px_var(--glow)] ring-1 ring-signal/50" />
                <span className="edge-metallic glow -ml-3 rounded-md py-1 pr-3 pl-5 font-mono text-[11px] font-semibold tracking-[0.24em] text-signal-ink uppercase [font-stretch:112.5%]">
                  Ready for duty
                </span>
              </motion.div>
            </div>

            <motion.div
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: 1.15, duration: 0.5, ease: ease.outExpo }}
            >
              <p className="eyebrow mt-8">Education complete{personaVersion ? ` · persona v${personaVersion}` : ""}</p>
              <h2 id="ready-title" className="display mt-2 text-[2.1rem] leading-tight font-medium">
                {name} is ready for duty.
              </h2>

              <dl className="mt-6 grid grid-cols-3 gap-px overflow-hidden rounded-xl border bg-border">
                {[
                  { label: "Sources", value: stats.sources },
                  { label: "Cited claims", value: stats.claims },
                  { label: "Open gaps", value: stats.gaps },
                ].map((s) => (
                  <div key={s.label} className="bg-sunken/60 px-2 py-3">
                    <dd className="display text-3xl tabular">
                      <CountUp value={s.value} />
                    </dd>
                    <dt className="eyebrow mt-1 !text-[10px]">{s.label}</dt>
                  </div>
                ))}
              </dl>

              <div className="mt-7 flex flex-col-reverse gap-2 sm:flex-row sm:justify-center">
                <Button asChild variant="outline" size="lg" className="h-10">
                  <Link href={`/agents/${agentId}/persona`} onClick={onClose}>
                    <UserRound data-icon="inline-start" />
                    Review persona
                  </Link>
                </Button>
                <Button asChild size="lg" className="h-10">
                  <Link ref={primary} href={`/agents/${agentId}`} onClick={onClose}>
                    Give it a task
                    <ArrowRight data-icon="inline-end" />
                  </Link>
                </Button>
              </div>
            </motion.div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
