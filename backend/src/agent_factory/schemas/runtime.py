"""Schemas for the Runtime ("On Duty") graph: planning, acting, verification, approvals."""

from __future__ import annotations

import json
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class TaskPlan(BaseModel):
    model_config = ConfigDict(extra="ignore", title="TaskPlan")

    in_scope: bool = Field(description="False if the request is outside this agent's job.")
    out_of_scope_reason: str = ""
    goal: str
    steps: list[str] = Field(default_factory=list, max_length=8)
    needs_external_action: bool = False


class ToolCall(BaseModel):
    model_config = ConfigDict(extra="ignore")

    tool: str
    args: dict[str, str] = Field(default_factory=dict)
    rationale: str = ""

    @field_validator("args", mode="before")
    @classmethod
    def _stringify_args(cls, value: object) -> object:
        # Models routinely emit numbers or booleans for string parameters; tools take strings.
        if isinstance(value, dict):
            return {str(k): v if isinstance(v, str) else json.dumps(v) for k, v in value.items()}
        return value


class ActDecision(BaseModel):
    model_config = ConfigDict(extra="ignore", title="ActDecision")

    thought: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list, max_length=3)
    ready_to_answer: bool = False


class Draft(BaseModel):
    model_config = ConfigDict(extra="ignore", title="Draft")

    answer: str = Field(description="Markdown answer. Cite evidence inline as [E1], [E2].")
    proposed_actions: list[ToolCall] = Field(default_factory=list, max_length=5)


class ExtractedClaims(BaseModel):
    model_config = ConfigDict(extra="ignore", title="ExtractedClaims")

    claims: list[str] = Field(default_factory=list, max_length=20)


class ClaimLabel(StrEnum):
    SUPPORTED = "supported"
    CONTRADICTED = "contradicted"
    UNVERIFIABLE = "unverifiable"


class ClaimJudgement(BaseModel):
    model_config = ConfigDict(extra="ignore", title="ClaimJudgement")

    label: ClaimLabel
    rationale: str = Field(default="", max_length=800)
    evidence_ids: list[str] = Field(default_factory=list)


class EvidenceRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    origin: Literal["knowledge", "web"]
    url: str
    title: str
    excerpt: str


class VerifiedClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str
    label: ClaimLabel
    rationale: str
    evidence: list[EvidenceRef]


class VerificationReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claims: list[VerifiedClaim]
    supported: int
    contradicted: int
    unverifiable: int
    revise_loops: int

    @property
    def status(self) -> Literal["verified", "partially_verified", "unverified", "no_claims"]:
        total = len(self.claims)
        if total == 0:
            return "no_claims"
        if self.supported == total:
            return "verified"
        if self.supported == 0:
            return "unverified"
        return "partially_verified"

    @classmethod
    def build(cls, claims: list[VerifiedClaim], revise_loops: int) -> VerificationReport:
        return cls(
            claims=claims,
            supported=sum(1 for c in claims if c.label is ClaimLabel.SUPPORTED),
            contradicted=sum(1 for c in claims if c.label is ClaimLabel.CONTRADICTED),
            unverifiable=sum(1 for c in claims if c.label is ClaimLabel.UNVERIFIABLE),
            revise_loops=revise_loops,
        )


class Revision(BaseModel):
    model_config = ConfigDict(extra="ignore", title="Revision")

    answer: str


class ActionOutcome(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool: str
    args: dict[str, str]
    status: Literal["executed", "rejected", "recommended", "blocked", "failed"]
    detail: str
