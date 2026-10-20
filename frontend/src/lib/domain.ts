import {
  BookOpenText,
  CircleAlert,
  CirclePause,
  FileText,
  Globe,
  Hand,
  MonitorPlay,
  type LucideIcon,
  Radar,
  ShieldCheck,
  Sparkles,
  Workflow,
} from "lucide-react";

import type { AgentStatus, AutonomyLevel, ClaimLabel, SourceType, VerificationStatus } from "@/lib/api/types";

export interface StatusMeta {
  label: string;
  tint: string;
  dot: string;
  icon: LucideIcon;
  live: boolean;
}

export const STATUS: Record<AgentStatus, StatusMeta> = {
  studying: { label: "Studying", tint: "tint-studying", dot: "bg-studying text-studying", icon: Radar, live: true },
  ready: {
    label: "Ready for Duty",
    tint: "tint-verified",
    dot: "bg-verified text-verified",
    icon: ShieldCheck,
    live: false,
  },
  working: { label: "Working", tint: "tint-signal", dot: "bg-signal text-signal", icon: Workflow, live: true },
  paused: {
    label: "Paused",
    tint: "tint-muted",
    dot: "bg-muted-foreground text-muted-foreground",
    icon: CirclePause,
    live: false,
  },
  awaiting_approval: {
    label: "Awaiting Approval",
    tint: "tint-unverifiable",
    dot: "bg-unverifiable text-unverifiable",
    icon: Hand,
    live: true,
  },
  failed: {
    label: "Failed",
    tint: "tint-contradicted",
    dot: "bg-contradicted text-contradicted",
    icon: CircleAlert,
    live: false,
  },
};

export interface AutonomyMeta {
  label: string;
  short: string;
  description: string;
  detail: string;
}

export const AUTONOMY: Record<AutonomyLevel, AutonomyMeta> = {
  advisor: {
    label: "Advisor",
    short: "Drafts only",
    description: "Drafts and recommends. Takes no external actions.",
    detail: "Every proposed action is returned to you as a recommendation.",
  },
  supervised: {
    label: "Supervised",
    short: "Asks first",
    description: "Acts freely on read-only work. Anything with side effects waits for your approval.",
    detail: "Approvals arrive in the inbox and on Telegram.",
  },
  full: {
    label: "Full Autonomy",
    short: "Acts, then reports",
    description: "Acts within its tool allowlist and budgets without per-action approval.",
    detail: "Hard guardrails and budgets still apply; it reports afterwards.",
  },
};

export const AUTONOMY_ORDER: AutonomyLevel[] = ["advisor", "supervised", "full"];

export const SOURCE_TYPES: Record<SourceType, { label: string; description: string; icon: LucideIcon }> = {
  web: { label: "Web", description: "Guides, how-tos and practitioner write-ups", icon: Globe },
  docs: { label: "Documentation", description: "Official docs, standards and SOPs", icon: BookOpenText },
  pdf: { label: "Manuals (PDF)", description: "Public manuals, handbooks and checklists", icon: FileText },
  youtube: { label: "YouTube", description: "Transcripts of tutorials and talks", icon: MonitorPlay },
};

export const SOURCE_TYPE_ORDER: SourceType[] = ["web", "docs", "pdf", "youtube"];

export const CLAIM: Record<ClaimLabel, { label: string; tint: string }> = {
  supported: { label: "Supported", tint: "tint-verified" },
  contradicted: { label: "Contradicted", tint: "tint-contradicted" },
  unverifiable: { label: "Unverifiable", tint: "tint-unverifiable" },
};

export const VERIFICATION: Record<VerificationStatus, { label: string; tint: string; description: string }> = {
  verified: { label: "Verified", tint: "tint-verified", description: "Every factual claim is supported by a source." },
  partially_verified: {
    label: "Partly verified",
    tint: "tint-unverifiable",
    description: "Some claims could not be confirmed. They are flagged below.",
  },
  unverified: {
    label: "Unverified",
    tint: "tint-contradicted",
    description: "No claim could be confirmed against sources. Treat as unchecked.",
  },
  no_claims: { label: "No factual claims", tint: "tint-muted", description: "Nothing in this answer needed checking." },
};

export const NEW_AGENT_ICON = Sparkles;
