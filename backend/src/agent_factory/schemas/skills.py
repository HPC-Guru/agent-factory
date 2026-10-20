"""Agent Skills: one portable skill per core task of an agent's job.

A skill follows the open Agent Skills format (https://agentskills.io/specification) as accepted by
Claude (claude.ai uploads, Claude Code, the Claude API) and other SKILL.md-compatible tools. We
validate against the strictest combination of those rules so every export works everywhere:

- name: 1–64 chars, lowercase a–z / 0–9 / single hyphens, no leading/trailing hyphen, must not
  contain the reserved words "anthropic" or "claude"; the skill folder carries the same name.
- description: 1–200 chars (claude.ai's upload limit; the open spec allows 1024), no XML tags,
  third person, says what the skill does and when to use it.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

NAME_MAX = 64
DESCRIPTION_MAX = 200
RESERVED_WORDS = ("anthropic", "claude")
NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_TAG_RE = re.compile(r"<[^<>]{0,200}>")


class SkillRuleError(ValueError):
    """A value breaks the Agent Skills naming or description rules."""


def strip_tags(text: str) -> str:
    """Remove anything shaped like an XML/HTML tag (not allowed in name or description)."""
    return _TAG_RE.sub("", text).replace("<", "").replace(">", "")


def slugify_name(raw: str) -> str:
    """Turn any title into a valid skill name: ascii, lowercase, single hyphens, ≤64, no reserved words."""
    ascii_text = unicodedata.normalize("NFKD", strip_tags(raw)).encode("ascii", "ignore").decode()
    words = [w for w in re.split(r"[^a-z0-9]+", ascii_text.lower()) if w]
    words = [w for w in words if not any(reserved in w for reserved in RESERVED_WORDS)]
    name = "-".join(words) or "skill"
    if len(name) > NAME_MAX:
        name = name[:NAME_MAX].rstrip("-")
        if "-" in name and len(name) == NAME_MAX:
            name = name.rsplit("-", 1)[0]
    return name


def validate_name(name: str) -> str:
    if not 1 <= len(name) <= NAME_MAX:
        raise SkillRuleError(f"name must be 1–{NAME_MAX} characters")
    if not NAME_RE.fullmatch(name):
        raise SkillRuleError("name may only use lowercase letters, digits and single hyphens")
    if any(reserved in name for reserved in RESERVED_WORDS):
        raise SkillRuleError("name must not contain the reserved words 'anthropic' or 'claude'")
    return name


def fit_description(raw: str) -> str:
    """Clean and shorten a description to the portable limit, ending on a whole word."""
    text = re.sub(r"\s+", " ", strip_tags(raw)).strip()
    if len(text) <= DESCRIPTION_MAX:
        return text
    cut = text[: DESCRIPTION_MAX - 1].rsplit(" ", 1)[0].rstrip(",;:")
    return cut + "…"


def validate_description(text: str) -> str:
    if not text.strip():
        raise SkillRuleError("description must not be empty")
    if len(text) > DESCRIPTION_MAX:
        raise SkillRuleError(f"description must be at most {DESCRIPTION_MAX} characters")
    if _TAG_RE.search(text) or "<" in text or ">" in text:
        raise SkillRuleError("description must not contain XML tags")
    return text


# ── LLM output ─────────────────────────────────────────────────────────────────


class SkillStep(BaseModel):
    title: str = Field(description="Imperative step title, e.g. 'Match deposits to the ledger'.")
    detail: str = Field(description="What to do and how to judge it, 1–3 sentences.")
    citation_ids: list[str] = Field(
        default_factory=list, description="Evidence ids (e.g. S3, K2) supporting this step."
    )


class SkillDraft(BaseModel):
    """Structured output the model returns for one task; normalised into SkillContent."""

    name: str = Field(description="Gerund-form skill name, e.g. 'reconciling-bank-accounts'.")
    title: str = Field(description="Human title, e.g. 'Reconciling bank accounts'.")
    description: str = Field(
        description=(
            "Third person, at most 200 characters: what the skill does and when to use it, with "
            "concrete trigger words. Example: 'Reconciles bank and card statements to the ledger at "
            "month end. Use when closing a month or when balances do not match.'"
        )
    )
    when_to_use: list[str] = Field(default_factory=list, description="Concrete trigger situations.")
    inputs: list[str] = Field(default_factory=list, description="What to gather before starting.")
    steps: list[SkillStep] = Field(description="The workflow, in order (3–10 steps).")
    quality_checks: list[str] = Field(default_factory=list, description="Checks before finishing.")
    escalate_when: list[str] = Field(default_factory=list, description="When to stop and ask a human.")
    out_of_scope: list[str] = Field(default_factory=list, description="What this skill must not do.")
    example_request: str = Field(default="", description="A realistic request that triggers the skill.")
    example_outcome: str = Field(default="", description="What a good result contains, briefly.")


# ── Stored / exported ──────────────────────────────────────────────────────────


class SkillSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    url: str
    title: str
    retrieved_at: datetime | None = None


class SkillKnowledge(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statement: str
    citation_ids: list[str] = Field(default_factory=list)


class SkillContent(BaseModel):
    """The editable, versioned skill. Rendered to SKILL.md + references/ on export."""

    model_config = ConfigDict(extra="forbid")

    name: str
    title: str = Field(min_length=1, max_length=120)
    description: str
    task: str = Field(default="", max_length=500)
    role_title: str = Field(default="", max_length=200)
    agent_name: str = Field(default="", max_length=80)
    tone: str = Field(default="", max_length=300)
    when_to_use: list[str] = Field(default_factory=list, max_length=12)
    inputs: list[str] = Field(default_factory=list, max_length=12)
    steps: list[SkillStep] = Field(default_factory=list, max_length=20)
    quality_checks: list[str] = Field(default_factory=list, max_length=15)
    escalate_when: list[str] = Field(default_factory=list, max_length=12)
    out_of_scope: list[str] = Field(default_factory=list, max_length=12)
    example_request: str = Field(default="", max_length=600)
    example_outcome: str = Field(default="", max_length=1200)
    knowledge: list[SkillKnowledge] = Field(default_factory=list, max_length=40)
    sources: list[SkillSource] = Field(default_factory=list, max_length=40)
    persona_version: int = 0
    origin: Literal["generated", "imported", "refined"] = "generated"
    # Imported skills keep the owner's SKILL.md (exported with repaired frontmatter) and extra files.
    raw_markdown: str = Field(default="", max_length=60_000)
    extra_files: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _has_instructions(self) -> Self:
        if not self.steps and not self.raw_markdown.strip():
            raise ValueError("a skill needs workflow steps or imported SKILL.md content")
        return self

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        return validate_name(value)

    @field_validator("description")
    @classmethod
    def _description(cls, value: str) -> str:
        return validate_description(value)
