"""Schemas for the Factory ("Education") graph: research plan, findings, coverage."""

from __future__ import annotations

import re
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from agent_factory.schemas.persona import SourceType

_KEY_RE = re.compile(r"[^a-z0-9]+")


def domain_key(name: str) -> str:
    return _KEY_RE.sub("_", name.strip().lower()).strip("_")[:48] or "general"


class KnowledgeDomain(BaseModel):
    model_config = ConfigDict(extra="ignore")

    key: str = Field(description="snake_case identifier, unique within the plan")
    name: str
    description: str
    queries: list[str] = Field(min_length=1, max_length=6)
    priority: int = Field(default=2, ge=1, le=3, description="1 = essential, 3 = nice to have")

    @field_validator("key")
    @classmethod
    def _key(cls, value: str) -> str:
        return domain_key(value)


class ResearchPlan(BaseModel):
    """analyze_job output: what an expert in this role must know, and how to find it."""

    model_config = ConfigDict(extra="ignore", title="ResearchPlan")

    role_title: str
    role_summary: str
    core_tasks: list[str] = Field(min_length=1, max_length=12)
    domains: list[KnowledgeDomain] = Field(min_length=1, max_length=10)
    tools_of_the_trade: list[str] = Field(default_factory=list, max_length=15)
    quality_standards: list[str] = Field(default_factory=list, max_length=12)
    regulations: list[str] = Field(default_factory=list, max_length=12)
    common_failure_modes: list[str] = Field(default_factory=list, max_length=12)
    competitors: list[str] = Field(
        default_factory=list,
        max_length=8,
        description="Competitors or best-in-class practitioners whose public material is worth studying.",
    )


class SourceNotes(BaseModel):
    """What the Factory keeps from a page: notes and short excerpts, never the full text."""

    model_config = ConfigDict(extra="ignore", title="SourceNotes")

    relevant: bool
    summary: str = Field(default="", max_length=1200)
    key_points: list[str] = Field(default_factory=list, max_length=10)
    excerpts: list[str] = Field(
        default_factory=list,
        max_length=3,
        description="Short verbatim quotes (each at most 300 characters).",
    )

    @field_validator("excerpts")
    @classmethod
    def _short_excerpts(cls, items: list[str]) -> list[str]:
        return [item.strip()[:300] for item in items if item.strip()]

    @field_validator("key_points")
    @classmethod
    def _trim_points(cls, items: list[str]) -> list[str]:
        return [item.strip()[:400] for item in items if item.strip()]


class Finding(BaseModel):
    """One researched source, reduced to notes. Lives in Factory graph state as a dict."""

    model_config = ConfigDict(extra="forbid")

    url: str
    title: str
    source_type: SourceType
    domain_key: str
    query: str
    retrieved_at: datetime
    content_hash: str
    notes: SourceNotes


class DomainCoverageJudgement(BaseModel):
    model_config = ConfigDict(extra="ignore", title="DomainCoverageJudgement")

    score: float = Field(ge=0.0, le=1.0)
    missing_topics: list[str] = Field(default_factory=list, max_length=6)
    follow_up_queries: list[str] = Field(default_factory=list, max_length=3)


class DomainCoverage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    domain_key: str
    name: str
    score: float
    source_count: int
    missing_topics: list[str]
    iteration: int


class ResearchTask(BaseModel):
    model_config = ConfigDict(extra="forbid")

    domain_key: str
    query: str
    source_type: SourceType
    iteration: int


class PersonaClaimDraft(BaseModel):
    model_config = ConfigDict(extra="ignore")

    domain: str
    statement: str
    citation_ids: list[str] = Field(default_factory=list)


class PersonaStandardDraft(BaseModel):
    model_config = ConfigDict(extra="ignore")

    statement: str
    citation_ids: list[str] = Field(default_factory=list)


class PersonaDraft(BaseModel):
    """synthesize_persona output, validated before any of it is stored."""

    model_config = ConfigDict(extra="ignore", title="PersonaDraft")

    role_summary: str
    system_prompt: str
    tone: str
    capabilities: list[str] = Field(min_length=1, max_length=15)
    out_of_scope: list[str] = Field(min_length=1, max_length=12)
    quality_standards: list[PersonaStandardDraft] = Field(default_factory=list, max_length=12)
    knowledge_summary: list[PersonaClaimDraft] = Field(default_factory=list, max_length=40)


class ClaimSupportJudgement(BaseModel):
    model_config = ConfigDict(extra="ignore", title="ClaimSupportJudgement")

    supported: bool
    rationale: str = Field(default="", max_length=600)


class LearningSummary(BaseModel):
    """What a Study or Refresh run added, sent to the UI and Telegram."""

    model_config = ConfigDict(extra="forbid")

    topic: str | None
    new_sources: int
    new_claims: list[str]
    sources: list[dict[str, str]]
    gaps: list[str]
    persona_version: int


class ClaimSupportItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    index: int = Field(ge=0)
    supported: bool
    rationale: str = Field(default="", max_length=600)


class BatchClaimSupport(BaseModel):
    """validate_persona output for a batch of claims."""

    model_config = ConfigDict(extra="ignore", title="BatchClaimSupport")

    results: list[ClaimSupportItem]


class StudyDelta(BaseModel):
    """synthesize_persona output for Study / Refresh runs: additions to an existing persona."""

    model_config = ConfigDict(extra="ignore", title="StudyDelta")

    learned_summary: str = Field(max_length=1500)
    new_knowledge: list[PersonaClaimDraft] = Field(default_factory=list, max_length=25)
    new_capabilities: list[str] = Field(default_factory=list, max_length=6)
    new_quality_standards: list[PersonaStandardDraft] = Field(default_factory=list, max_length=6)
