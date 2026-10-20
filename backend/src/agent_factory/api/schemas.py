"""HTTP request/response models. The frontend's TypeScript client is generated from these."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from agent_factory.schemas.persona import (
    AutonomyLevel,
    AvatarSpec,
    Guardrails,
    PersonaContent,
    QualityStandard,
    SourceType,
)
from agent_factory.schemas.research import ResearchPlan
from agent_factory.schemas.seed import Seed
from agent_factory.schemas.skills import SkillContent, SkillStep


class ApiModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ── Auth ─────────────────────────────────────────────────────────────────────


class UserOut(ApiModel):
    id: uuid.UUID
    email: str
    display_name: str


class AuthState(ApiModel):
    needs_setup: bool
    user: UserOut | None


class SetupIn(BaseModel):
    email: EmailStr
    display_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=12, max_length=256)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


# ── Agents ───────────────────────────────────────────────────────────────────


AgentStatusLiteral = Literal["studying", "ready", "working", "paused", "awaiting_approval", "failed"]


class KnowledgeCounts(ApiModel):
    sources: int
    chunks: int


class AgentSummary(ApiModel):
    id: uuid.UUID
    name: str
    avatar: AvatarSpec
    status: AgentStatusLiteral
    paused: bool
    persona_version: int
    guardrails_version: int
    autonomy_level: AutonomyLevel
    role_title: str
    role_summary: str
    source_types: list[SourceType]
    knowledge: KnowledgeCounts
    pending_approvals: int
    created_at: datetime
    updated_at: datetime


class ResearchRunOut(ApiModel):
    id: uuid.UUID
    kind: Literal["initial", "study", "refresh"]
    topic: str | None
    status: str
    coverage: list[dict[str, Any]]
    gaps: list[dict[str, Any]]
    learning: dict[str, Any] | None
    learned_summary: str
    tokens_used: int
    cost_usd: float
    error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class AgentDetail(AgentSummary):
    job_description: str
    research_plan: ResearchPlan | None
    latest_research: ResearchRunOut | None


class CreateAgentIn(BaseModel):
    job_description: str = Field(min_length=40, max_length=20_000)
    name: str | None = Field(default=None, max_length=80)
    autonomy_level: AutonomyLevel = AutonomyLevel.SUPERVISED
    source_types: list[SourceType] = Field(
        default_factory=lambda: [SourceType.WEB, SourceType.DOCS, SourceType.PDF, SourceType.YOUTUBE]
    )
    avatar: AvatarSpec | None = None
    seed: Seed | None = Field(
        default=None,
        description="Bring-your-own persona and SKILL.md files (from POST /api/skills/import/preview).",
    )


class CreateAgentOut(ApiModel):
    agent: AgentSummary
    research_run_id: uuid.UUID


class StudyIn(BaseModel):
    topic: str | None = Field(default=None, max_length=500)


# ── Persona & guardrails ─────────────────────────────────────────────────────


class VersionSummary(ApiModel):
    version: int
    created_at: datetime
    author: str
    change_note: str


class PersonaVersionOut(VersionSummary):
    content: PersonaContent


class PersonaUpdateIn(BaseModel):
    """Editable persona fields. Knowledge claims can be removed but not invented by hand."""

    name: str = Field(min_length=1, max_length=80)
    avatar: AvatarSpec
    role_summary: str = Field(max_length=2000)
    system_prompt: str = Field(min_length=20, max_length=20_000)
    tone: str = Field(max_length=500)
    capabilities: list[str] = Field(max_length=40)
    out_of_scope: list[str] = Field(max_length=40)
    quality_standards: list[QualityStandard] = Field(max_length=40)
    remove_claim_ids: list[str] = Field(default_factory=list)
    change_note: str = Field(min_length=1, max_length=500)


class FieldChange(ApiModel):
    field: str
    before: Any
    after: Any


class DiffOut(ApiModel):
    from_version: int
    to_version: int
    changes: list[FieldChange]


class RollbackIn(BaseModel):
    version: int = Field(ge=1)


class GuardrailsVersionOut(VersionSummary):
    content: Guardrails


class GuardrailsUpdateIn(BaseModel):
    guardrails: Guardrails
    change_note: str = Field(min_length=1, max_length=500)


class ToolSpecOut(ApiModel):
    name: str
    title: str
    description: str
    parameters: dict[str, str]
    external_side_effects: bool


class PolicyOut(ApiModel):
    tools: list[ToolSpecOut]
    hard_guardrails: list[str]


# ── Knowledge ────────────────────────────────────────────────────────────────


class SourceOut(ApiModel):
    id: uuid.UUID
    url: str
    title: str
    source_type: SourceType
    domain_key: str
    summary: str
    excerpts: list[str]
    retrieved_at: datetime
    chunk_count: int
    citation_id: str | None


class SourcePage(ApiModel):
    items: list[SourceOut]
    total: int


class KnowledgeHitOut(ApiModel):
    source_id: uuid.UUID
    url: str
    title: str
    source_type: str
    domain_key: str
    text: str
    score: float
    retrieved_at: datetime


class DomainStat(ApiModel):
    domain_key: str
    name: str
    sources: int
    chunks: int
    newest: datetime | None
    oldest: datetime | None


class KnowledgeStats(ApiModel):
    total_sources: int
    total_chunks: int
    claims: int
    by_domain: list[DomainStat]
    by_type: dict[str, int]
    newest: datetime | None
    oldest: datetime | None


# ── Conversations & tasks ────────────────────────────────────────────────────


class ConversationOut(ApiModel):
    id: uuid.UUID
    channel: str
    title: str
    created_at: datetime
    updated_at: datetime


class MessageOut(ApiModel):
    id: uuid.UUID
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime
    task_run_id: uuid.UUID | None
    verification: dict[str, Any] | None
    actions: list[dict[str, Any]]
    persona_version: int | None
    task_status: str | None


class SendMessageIn(BaseModel):
    content: str = Field(min_length=1, max_length=20_000)
    conversation_id: uuid.UUID | None = None


class SendMessageOut(ApiModel):
    conversation_id: uuid.UUID
    message_id: uuid.UUID
    task_run_id: uuid.UUID


class TaskRunOut(ApiModel):
    id: uuid.UUID
    agent_id: uuid.UUID
    conversation_id: uuid.UUID
    input: str
    status: str
    interrupt_reason: str | None
    steps: list[dict[str, Any]]
    persona_version: int
    tokens_used: int
    cost_usd: float
    error: str | None
    created_at: datetime
    finished_at: datetime | None


# ── Approvals ────────────────────────────────────────────────────────────────


class ApprovalOut(ApiModel):
    id: uuid.UUID
    agent_id: uuid.UUID
    agent_name: str
    task_run_id: uuid.UUID
    tool: str
    args: dict[str, Any]
    rationale: str
    preview: str
    status: Literal["pending", "approved", "rejected", "expired"]
    requested_at: datetime
    decided_at: datetime | None
    decided_by: str | None
    decision_channel: str | None
    note: str


class DecisionIn(BaseModel):
    approve: bool
    note: str = Field(default="", max_length=1000)


# ── Settings ─────────────────────────────────────────────────────────────────


class ServiceStatus(ApiModel):
    name: str
    status: Literal["ok", "degraded", "down", "not_configured"]
    detail: str


class TelegramStatus(ApiModel):
    enabled: bool
    mode: Literal["polling", "webhook"]
    bot_username: str | None
    webhook_url: str | None
    linked_chats: int


class SettingsOut(ApiModel):
    app_env: Literal["local", "codespaces", "aws"]
    app_env_source: Literal["explicit", "codespaces", "default"]
    llm_provider: str
    research_model: str
    verifier_model: str
    agent_model: str
    embedding_provider: str
    embedding_model: str
    search_provider: str
    extract_provider: str
    youtube_transcripts: bool
    budgets: dict[str, float]
    research_limits: dict[str, float]
    telegram: TelegramStatus
    services: list[ServiceStatus]
    circuit_breakers: dict[str, str]


class CredentialOut(ApiModel):
    name: str
    configured: bool
    source: Literal["database", "environment"] | None
    last4: str | None
    updated_at: datetime | None


class CredentialIn(BaseModel):
    value: str = Field(min_length=8, max_length=2000)


class LinkCodeOut(ApiModel):
    code: str
    expires_at: datetime
    bot_username: str | None
    deep_link: str | None


class TelegramLinkOut(ApiModel):
    id: uuid.UUID
    chat_id: int
    chat_title: str
    linked_at: datetime
    active_agent_id: uuid.UUID | None


class AuditOut(ApiModel):
    id: int
    actor: str
    action: str
    agent_id: uuid.UUID | None
    target: str
    details: dict[str, Any]
    created_at: datetime


class EventOut(ApiModel):
    id: int
    type: str
    agent_id: str | None
    run_id: str | None
    payload: dict[str, Any]
    created_at: str


class ImportOut(ApiModel):
    agent_id: uuid.UUID
    name: str


# ── Skills ───────────────────────────────────────────────────────────────────


class SkillSummary(ApiModel):
    agent_id: uuid.UUID
    agent_name: str
    role_title: str
    name: str
    title: str
    description: str
    task: str
    version: int
    persona_version: int
    step_count: int
    source_count: int
    origin: Literal["generated", "imported", "refined"]
    author: str
    created_at: datetime
    updated_at: datetime


class SkillDetail(SkillSummary):
    content: SkillContent
    files: dict[str, str]
    versions: list[VersionSummary]
    license: str


class SkillVersionOut(ApiModel):
    version: int
    created_at: datetime
    author: str
    change_note: str
    content: SkillContent


class SkillUpdateIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=200)
    when_to_use: list[str] = Field(default_factory=list, max_length=12)
    inputs: list[str] = Field(default_factory=list, max_length=12)
    steps: list[SkillStep] = Field(min_length=1, max_length=20)
    quality_checks: list[str] = Field(default_factory=list, max_length=15)
    escalate_when: list[str] = Field(default_factory=list, max_length=12)
    out_of_scope: list[str] = Field(default_factory=list, max_length=12)
    example_request: str = Field(default="", max_length=600)
    example_outcome: str = Field(default="", max_length=1200)
    change_note: str = Field(default="", max_length=500)


class SkillsJobOut(ApiModel):
    status: Literal["queued"]
    message: str
