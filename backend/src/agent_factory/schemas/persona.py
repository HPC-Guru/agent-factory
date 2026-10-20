"""Persona and Guardrails schemas (versioned, exportable).

`PersonaContent` is what a persona version stores. `Guardrails` is versioned separately.
`Persona` is the composed, exportable document (content + current guardrails + identity) and is
the schema behind `persona.json`. `PERSONA_SCHEMA_VERSION` changes only with a migration path in
`personas/importer.py`.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

PERSONA_SCHEMA_VERSION: Literal["1.0"] = "1.0"


class AutonomyLevel(StrEnum):
    ADVISOR = "advisor"
    SUPERVISED = "supervised"
    FULL = "full"


class SourceType(StrEnum):
    WEB = "web"
    DOCS = "docs"
    PDF = "pdf"
    YOUTUBE = "youtube"


class AvatarSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["monogram", "emoji"] = "monogram"
    value: str = Field(min_length=1, max_length=8)
    hue: int = Field(default=24, ge=0, le=359, description="OKLCH hue of the avatar plate.")


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="Stable citation id within this persona, e.g. 'S3'.")
    source_id: UUID
    url: str
    title: str
    source_type: SourceType
    retrieved_at: datetime


class KnowledgeClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    domain: str
    statement: str = Field(min_length=3, max_length=600)
    citation_ids: list[str] = Field(min_length=1)


class QualityStandard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statement: str = Field(min_length=3, max_length=400)
    citation_ids: list[str] = Field(default_factory=list)


class ResearchGap(BaseModel):
    model_config = ConfigDict(extra="forbid")

    domain: str
    description: str
    reason: str
    source_type: SourceType | None = None
    url: str | None = None


class ChangelogEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int
    at: datetime
    author: str
    summary: str


class PersonaContent(BaseModel):
    """The editable, versioned part of a persona. One row per version; never mutated."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    avatar: AvatarSpec
    role_summary: str = Field(max_length=2000)
    system_prompt: str = Field(max_length=20000)
    tone: str = Field(max_length=500)
    capabilities: list[str] = Field(default_factory=list)
    out_of_scope: list[str] = Field(default_factory=list)
    quality_standards: list[QualityStandard] = Field(default_factory=list)
    knowledge_summary: list[KnowledgeClaim] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    research_gaps: list[ResearchGap] = Field(default_factory=list)
    changelog: list[ChangelogEntry] = Field(default_factory=list)

    @field_validator("capabilities", "out_of_scope")
    @classmethod
    def _strip_empty(cls, items: list[str]) -> list[str]:
        return [item.strip() for item in items if item.strip()]


class Budgets(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_token_budget: int = Field(ge=1000, le=10_000_000)
    run_cost_budget_usd: float = Field(ge=0.0, le=1000.0)
    max_actions_per_run: int = Field(default=5, ge=0, le=50)


class Guardrails(BaseModel):
    """Editable per-agent guardrails. Hard guardrails (HARD_GUARDRAILS) are not part of this."""

    model_config = ConfigDict(extra="forbid")

    autonomy_level: AutonomyLevel = AutonomyLevel.SUPERVISED
    tool_allowlist: list[str] = Field(default_factory=list)
    blocked_domains: list[str] = Field(default_factory=list)
    allowed_action_hosts: list[str] = Field(
        default_factory=list,
        description="Hosts the post_webhook action may call. Empty means the action is unusable.",
    )
    budgets: Budgets
    require_approval_for: list[str] = Field(
        default_factory=list,
        description="Extra tools that need approval even under Full Autonomy.",
    )
    notes: str = Field(default="", max_length=2000)

    @field_validator("blocked_domains", "allowed_action_hosts")
    @classmethod
    def _normalise_hosts(cls, hosts: list[str]) -> list[str]:
        cleaned = {h.strip().lower().removeprefix("www.") for h in hosts if h.strip()}
        return sorted(cleaned)


HARD_GUARDRAILS: tuple[str, ...] = (
    "Never spend money or initiate purchases, payments, or transfers.",
    "Never request, store, or transmit credentials, secrets, or payment card data.",
    "Never create accounts or sign up for services.",
    "Never take illegal actions or actions that violate a site's terms of service.",
    "Stop cleanly and report when the per-run token or cost budget is exhausted.",
    "Honour the kill switch (/pause or the Pause button) within one graph step.",
)


class Persona(BaseModel):
    """The full persona document: what `persona.json` contains and what import accepts."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = PERSONA_SCHEMA_VERSION
    id: UUID
    agent_id: UUID
    version: int = Field(ge=1)
    guardrails_version: int = Field(ge=1)
    created_at: datetime
    source_job_description: str
    name: str
    avatar: AvatarSpec
    role_summary: str
    system_prompt: str
    tone: str
    capabilities: list[str]
    out_of_scope: list[str]
    autonomy_level: AutonomyLevel
    guardrails: Guardrails
    tool_allowlist: list[str]
    hard_guardrails: list[str] = Field(default_factory=lambda: list(HARD_GUARDRAILS))
    quality_standards: list[QualityStandard]
    knowledge_summary: list[KnowledgeClaim]
    citations: list[Citation]
    research_gaps: list[ResearchGap]
    changelog: list[ChangelogEntry]

    @classmethod
    def compose(
        cls,
        *,
        persona_id: UUID,
        agent_id: UUID,
        version: int,
        guardrails_version: int,
        created_at: datetime,
        job_description: str,
        content: PersonaContent,
        guardrails: Guardrails,
    ) -> Persona:
        return cls(
            id=persona_id,
            agent_id=agent_id,
            version=version,
            guardrails_version=guardrails_version,
            created_at=created_at,
            source_job_description=job_description,
            name=content.name,
            avatar=content.avatar,
            role_summary=content.role_summary,
            system_prompt=content.system_prompt,
            tone=content.tone,
            capabilities=content.capabilities,
            out_of_scope=content.out_of_scope,
            autonomy_level=guardrails.autonomy_level,
            guardrails=guardrails,
            tool_allowlist=guardrails.tool_allowlist,
            quality_standards=content.quality_standards,
            knowledge_summary=content.knowledge_summary,
            citations=content.citations,
            research_gaps=content.research_gaps,
            changelog=content.changelog,
        )

    def content(self) -> PersonaContent:
        return PersonaContent(
            name=self.name,
            avatar=self.avatar,
            role_summary=self.role_summary,
            system_prompt=self.system_prompt,
            tone=self.tone,
            capabilities=self.capabilities,
            out_of_scope=self.out_of_scope,
            quality_standards=self.quality_standards,
            knowledge_summary=self.knowledge_summary,
            citations=self.citations,
            research_gaps=self.research_gaps,
            changelog=self.changelog,
        )
