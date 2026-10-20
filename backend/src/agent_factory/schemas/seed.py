"""Bring-your-own material: an existing persona and SKILL.md files supplied when creating an agent.

The education treats this as the owner's starting point. It steers the research plan toward the
imported skills' tasks, shapes the persona's tone, scope and rules, and is refined into new cited
versions. It is never treated as evidence: factual claims still need researched sources.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from agent_factory.research.untrusted import neutralise

PERSONA_MAX_CHARS = 40_000
SKILL_MAX_CHARS = 60_000
SKILL_FILE_MAX_CHARS = 60_000
MAX_SKILLS = 20
MAX_EXTRA_FILES = 20


class SeedPersona(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(max_length=200)
    format: Literal["agent-factory-json", "json", "markdown", "text"]
    text: str = Field(min_length=1, max_length=PERSONA_MAX_CHARS)
    name: str = Field(default="", max_length=80)


class SeedSkill(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    description: str
    title: str = Field(default="", max_length=120)
    raw_markdown: str = Field(min_length=1, max_length=SKILL_MAX_CHARS)
    extra_files: dict[str, str] = Field(default_factory=dict)
    filename: str = Field(default="", max_length=300)
    warnings: list[str] = Field(default_factory=list)


class Seed(BaseModel):
    model_config = ConfigDict(extra="forbid")

    persona: SeedPersona | None = None
    skills: list[SeedSkill] = Field(default_factory=list, max_length=MAX_SKILLS)


def seed_brief(seed: Seed, *, max_chars: int = 6000) -> str:
    """Short, neutralised summary of the imported material for the research planner."""
    parts: list[str] = []
    if seed.persona is not None:
        parts.append("OWNER'S EXISTING PERSONA (excerpt):\n" + neutralise(seed.persona.text)[:3000])
    if seed.skills:
        lines = [f"- {s.name}: {neutralise(s.description)}" for s in seed.skills]
        parts.append("OWNER'S EXISTING SKILLS (each must be covered by the research):\n" + "\n".join(lines))
    return "\n\n".join(parts)[:max_chars]
