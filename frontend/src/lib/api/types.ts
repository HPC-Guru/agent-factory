/**
 * Named aliases for generated OpenAPI schemas, plus typed views of the few payloads the backend
 * stores as free-form JSON (verification reports, task steps, coverage, learning summaries).
 * Those shapes mirror backend/src/agent_factory/schemas/{runtime,research}.py.
 */
import type { components } from "./schema";

type Schemas = components["schemas"];

export type AgentSummary = Schemas["AgentSummary"];
export type AgentDetail = Schemas["AgentDetail"];
export type AgentStatus = AgentSummary["status"];
export type AutonomyLevel = Schemas["AutonomyLevel"];
export type SourceType = Schemas["SourceType"];
export type AvatarSpec = Schemas["AvatarSpec"];
export type ResearchRun = Schemas["ResearchRunOut"];
export type ResearchPlan = Schemas["ResearchPlan"];
export type PersonaVersion = Schemas["PersonaVersionOut"];
export type PersonaContent = Schemas["PersonaContent"];
export type PersonaUpdate = Schemas["PersonaUpdateIn"];
export type VersionSummary = Schemas["VersionSummary"];
export type DiffOut = Schemas["DiffOut"];
export type FieldChange = Schemas["FieldChange"];
export type Guardrails = Schemas["Guardrails"];
export type GuardrailsVersion = Schemas["GuardrailsVersionOut"];
export type Policy = Schemas["PolicyOut"];
export type ToolSpec = Schemas["ToolSpecOut"];
export type Source = Schemas["SourceOut"];
export type KnowledgeHit = Schemas["KnowledgeHitOut"];
export type KnowledgeStats = Schemas["KnowledgeStats"];
export type Conversation = Schemas["ConversationOut"];
export type Message = Schemas["MessageOut"];
export type TaskRun = Schemas["TaskRunOut"];
export type Approval = Schemas["ApprovalOut"];
export type AuditEntry = Schemas["AuditOut"];
export type SettingsInfo = Schemas["SettingsOut"];
export type ServiceStatus = Schemas["ServiceStatus"];
export type Credential = Schemas["CredentialOut"];
export type TelegramLink = Schemas["TelegramLinkOut"];
export type LinkCode = Schemas["LinkCodeOut"];
export type AgentEvent = Schemas["EventOut"];
export type User = Schemas["UserOut"];
export type KnowledgeClaim = Schemas["KnowledgeClaim"];
export type Citation = Schemas["Citation"];
export type QualityStandard = Schemas["QualityStandard"];
export type ResearchGap = Schemas["ResearchGap"];
export type SkillSummary = Schemas["SkillSummary"];
export type SkillDetail = Schemas["SkillDetail"];
export type SkillContent = Schemas["SkillContent"];
export type SkillStep = Schemas["SkillStep"];
export type SkillVersion = Schemas["SkillVersionOut"];
export type SkillUpdate = Schemas["SkillUpdateIn"];
export type Seed = Schemas["Seed"];
export type SeedSkill = Schemas["SeedSkill"];

export type ClaimLabel = "supported" | "contradicted" | "unverifiable";
export type VerificationStatus = "verified" | "partially_verified" | "unverified" | "no_claims";

export interface EvidenceRef {
  id: string;
  origin: "knowledge" | "web";
  url: string;
  title: string;
  excerpt: string;
}

export interface VerifiedClaim {
  text: string;
  label: ClaimLabel;
  rationale: string;
  evidence: EvidenceRef[];
}

export interface VerificationPayload {
  status: VerificationStatus;
  report: {
    claims: VerifiedClaim[];
    supported: number;
    contradicted: number;
    unverifiable: number;
    revise_loops: number;
  };
  sources: { id: string; url: string; title: string; origin: "knowledge" | "web" }[];
}

export interface ActionOutcome {
  tool: string;
  args: Record<string, string>;
  status: "executed" | "rejected" | "recommended" | "blocked" | "failed";
  detail: string;
}

export interface TaskStep {
  at: string;
  node: string;
  detail: string;
  [key: string]: unknown;
}

export interface DomainCoverage {
  domain_key: string;
  name: string;
  score: number;
  iteration: number;
  source_count: number;
  missing_topics: string[];
}

export interface LearningSummary {
  topic: string | null;
  new_sources: number;
  new_claims: string[];
  sources: { id?: string; url: string; title: string }[];
  gaps: string[];
  persona_version: number;
}

export function verificationOf(message: Message): VerificationPayload | null {
  const value = message.verification as VerificationPayload | null;
  return value && typeof value === "object" && "status" in value ? value : null;
}

export function actionsOf(message: Message): ActionOutcome[] {
  return (message.actions ?? []) as unknown as ActionOutcome[];
}

export function stepsOf(run: TaskRun): TaskStep[] {
  return (run.steps ?? []) as unknown as TaskStep[];
}

export function coverageOf(run: ResearchRun | null | undefined): DomainCoverage[] {
  return ((run?.coverage ?? []) as unknown as DomainCoverage[]).filter((c) => typeof c.score === "number");
}

export function gapsOf(run: ResearchRun | null | undefined): ResearchGap[] {
  return (run?.gaps ?? []) as unknown as ResearchGap[];
}

export function learningOf(run: ResearchRun | null | undefined): LearningSummary | null {
  return (run?.learning ?? null) as LearningSummary | null;
}
