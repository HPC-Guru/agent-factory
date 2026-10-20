"""Render a SkillContent into an Agent Skills folder and package skills as zip files.

Folder layout (one level of references, as the spec and Anthropic's guidance recommend):

    <name>/
      SKILL.md                 frontmatter + workflow (kept short; loaded when the skill triggers)
      references/knowledge.md  cited knowledge for this task (loaded on demand)
      references/sources.md    source list for every citation id (loaded on demand)

Zips put the skill folder at the root, which is what claude.ai's skill upload expects.
"""

from __future__ import annotations

import io
import posixpath
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass

from agent_factory.schemas.skills import SkillContent, strip_tags
from agent_factory.skills.frontmatter import split_frontmatter, write_frontmatter


def _cite(ids: Sequence[str]) -> str:
    return f" [{', '.join(ids)}]" if ids else ""


def _clean(text: str) -> str:
    return strip_tags(text).strip()


@dataclass(frozen=True, slots=True)
class Provenance:
    """Ownership and lineage stamped into every exported skill (the library's IP record)."""

    license: str = ""
    publisher: str = ""
    version: int = 0
    created: str = ""  # ISO date the skill was first generated
    updated: str = ""  # ISO date of this version


def render_skill_md(skill: SkillContent, provenance: Provenance | None = None) -> str:
    prov = provenance or Provenance()
    meta = {
        "generated-by": "agent-factory",
        "publisher": prov.publisher,
        "source-agent": skill.agent_name,
        "role": skill.role_title,
        "persona-version": str(skill.persona_version),
        "skill-version": str(prov.version) if prov.version else "",
        "created": prov.created,
        "updated": prov.updated,
        "citations": str(len(skill.sources)),
        "origin": skill.origin,
    }
    if skill.raw_markdown:
        return _render_imported(skill, prov, meta)
    lines = [
        write_frontmatter(
            name=skill.name, description=skill.description, license=prov.license, metadata=meta
        ),
        "",
        f"# {_clean(skill.title)}",
        "",
    ]
    role = f"Work as a {skill.role_title}." if skill.role_title else ""
    tone = f" Tone: {skill.tone.rstrip('.')}." if skill.tone else ""
    if role or tone:
        lines += [f"{role}{tone}".strip(), ""]
    if skill.task:
        lines += [f"Covers the task: *{_clean(skill.task)}*.", ""]

    def section(title: str, items: Sequence[str], *, checkbox: bool = False) -> None:
        if not items:
            return
        lines.extend([f"## {title}", ""])
        lines.extend(f"- {'[ ] ' if checkbox else ''}{_clean(item)}" for item in items)
        lines.append("")

    section("When to use", skill.when_to_use)
    section("Gather first", skill.inputs)

    lines += ["## Workflow", "", "Copy this checklist and track progress:", "", "```"]
    lines += [f"- [ ] Step {i}: {_clean(step.title)}" for i, step in enumerate(skill.steps, 1)]
    lines += ["```", ""]
    for i, step in enumerate(skill.steps, 1):
        lines += [
            f"**Step {i}: {_clean(step.title)}**",
            "",
            f"{_clean(step.detail)}{_cite(step.citation_ids)}",
            "",
        ]

    section("Quality checks", skill.quality_checks, checkbox=True)
    section("Stop and ask a human when", skill.escalate_when)
    section("Out of scope", skill.out_of_scope)

    if skill.example_request or skill.example_outcome:
        lines += ["## Example", ""]
        if skill.example_request:
            lines += [f"**Request:** {_clean(skill.example_request)}", ""]
        if skill.example_outcome:
            lines += [f"**A good result:** {_clean(skill.example_outcome)}", ""]

    lines += [
        "## Evidence",
        "",
        "Bracketed ids like [S3] point to public sources researched for this role.",
        "",
        "- Cited knowledge for this task: [references/knowledge.md](references/knowledge.md)",
        "- Where each id comes from: [references/sources.md](references/sources.md)",
        "",
        "If a fact you need is not in the cited knowledge, say so instead of guessing.",
        "",
    ]
    return "\n".join(lines)


def _render_imported(skill: SkillContent, prov: Provenance, meta: dict[str, str]) -> str:
    """The owner's SKILL.md body, verbatim, under repaired and provenance-stamped frontmatter."""
    original, body = split_frontmatter(skill.raw_markdown)
    raw_meta = original.get("metadata")
    original_meta = {str(k): str(v) for k, v in raw_meta.items()} if isinstance(raw_meta, dict) else {}
    extra = {k: v for k, v in original.items() if k not in {"name", "description", "license", "metadata"}}
    license_text = prov.license or str(original.get("license") or "")
    front = write_frontmatter(
        name=skill.name,
        description=skill.description,
        license=license_text,
        metadata={**original_meta, **meta},
        extra=extra,
    )
    return f"{front}\n\n{body.lstrip()}".rstrip() + "\n"


def _safe_path(path: str) -> str | None:
    clean = posixpath.normpath(path.replace("\\", "/").lstrip("/"))
    if clean.startswith("..") or clean in {".", ""} or clean.lower() == "skill.md":
        return None
    return clean


def render_knowledge_md(skill: SkillContent) -> str:
    lines = [f"# Knowledge for {_clean(skill.title)}", ""]
    if not skill.knowledge:
        lines.append("No cited knowledge was attached to this skill.")
        return "\n".join(lines) + "\n"
    lines += ["Statements below are backed by the sources listed in sources.md.", ""]
    lines += [f"- {_clean(k.statement)}{_cite(k.citation_ids)}" for k in skill.knowledge]
    return "\n".join(lines) + "\n"


def render_sources_md(skill: SkillContent) -> str:
    lines = [f"# Sources for {_clean(skill.title)}", ""]
    if not skill.sources:
        lines.append("No sources were attached to this skill.")
        return "\n".join(lines) + "\n"
    lines += ["| Id | Source | Retrieved |", "| --- | --- | --- |"]
    for source in skill.sources:
        title = _clean(source.title).replace("|", "/") or source.url
        when = source.retrieved_at.date().isoformat() if source.retrieved_at else ""
        lines.append(f"| {source.id} | [{title}]({source.url}) | {when} |")
    return "\n".join(lines) + "\n"


def skill_files(skill: SkillContent, provenance: Provenance | None = None) -> dict[str, str]:
    """Files of one skill, keyed by path relative to the skill folder."""
    files = {"SKILL.md": render_skill_md(skill, provenance)}
    if not skill.raw_markdown or skill.knowledge or skill.sources:
        files["references/knowledge.md"] = render_knowledge_md(skill)
        files["references/sources.md"] = render_sources_md(skill)
    for path, text in skill.extra_files.items():
        safe = _safe_path(path)
        if safe is None:
            continue
        if safe in files:  # an owner file would collide with a generated one: keep both
            safe = posixpath.join(posixpath.dirname(safe), f"original-{posixpath.basename(safe)}")
        files[safe] = text
    return files


def _write_skill(archive: zipfile.ZipFile, skill: SkillContent, provenance: Provenance | None) -> None:
    for path, text in skill_files(skill, provenance).items():
        archive.writestr(f"{skill.name}/{path}", text)


def zip_skill(skill: SkillContent, provenance: Provenance | None = None) -> bytes:
    """One skill, folder at the zip root — ready for claude.ai's skill upload."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        _write_skill(archive, skill, provenance)
    return buffer.getvalue()


INSTALL_GUIDE = """# Installing these skills

Each folder is an Agent Skill (SKILL.md format, https://agentskills.io).

## Claude (claude.ai and the desktop apps)
Upload one skill at a time as a zip whose root is the skill folder (download single skills from
Agent Factory, or zip a folder from here). Add it in Settings, then enable it under Customize > Skills.
Requires a plan with code execution enabled.

## Claude Code
Copy the folders into ~/.claude/skills/ (for you) or .claude/skills/ (for one project).
Claude Code discovers them automatically.

## Claude API
Upload each folder through the Skills API (/v1/skills) and attach it with the code execution tool.

## Other tools and LLMs
Tools that read SKILL.md folders can use them as they are. For a plain chat model, paste the
contents of SKILL.md into the system prompt or custom instructions and attach the references.
"""


def zip_skill_set(skills: Sequence[tuple[SkillContent, Provenance]], *, title: str) -> bytes:
    """Several skills, one folder each (names are unique), plus an index and install guide."""
    index = [f"# {title}", "", "| Skill | Source agent | What it does |", "| --- | --- | --- |"]
    index += [f"| `{s.name}/` | {_clean(s.agent_name)} | {_clean(s.description)} |" for s, _ in skills]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("README.md", "\n".join(index) + "\n\n" + INSTALL_GUIDE)
        for skill, provenance in skills:
            _write_skill(archive, skill, provenance)
    return buffer.getvalue()
