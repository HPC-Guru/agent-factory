"""Parse bring-your-own uploads: a persona file and SKILL.md files or zips of skill folders.

Accepted:
  persona  .json (Agent Factory persona.json or any JSON with prompt/persona fields), .md, .txt
  skills   SKILL.md files (any case), or .zip archives containing one or more skill folders
           (as exported by Agent Factory, Claude, or any Agent Skills tool)

Names and descriptions are repaired to the Agent Skills rules where possible; every repair is
reported as a warning so the owner sees exactly what changed before creating the agent.
"""

from __future__ import annotations

import io
import json
import posixpath
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass

from agent_factory.errors import InvalidInputError
from agent_factory.schemas.seed import (
    MAX_EXTRA_FILES,
    MAX_SKILLS,
    PERSONA_MAX_CHARS,
    SKILL_FILE_MAX_CHARS,
    SKILL_MAX_CHARS,
    Seed,
    SeedPersona,
    SeedSkill,
)
from agent_factory.schemas.skills import (
    DESCRIPTION_MAX,
    SkillRuleError,
    fit_description,
    slugify_name,
    strip_tags,
    validate_name,
)
from agent_factory.skills.frontmatter import split_frontmatter

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
_TEXT_SUFFIXES = (".md", ".txt", ".json", ".yaml", ".yml", ".csv")


@dataclass(frozen=True, slots=True)
class Upload:
    filename: str
    data: bytes


def _decode(data: bytes, filename: str) -> str:
    for encoding in ("utf-8-sig", "utf-16"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise InvalidInputError(f"{filename} is not a UTF-8 text file")


# ── Persona ─────────────────────────────────────────────────────────────────


def _persona_from_json(payload: object) -> tuple[str, str, str]:
    """(format, text, name) from Agent Factory persona.json or generic JSON."""
    if isinstance(payload, dict):
        content = payload.get("content") if isinstance(payload.get("content"), dict) else payload
        assert isinstance(content, dict)
        if "system_prompt" in content and "role_summary" in content:
            lines = [
                f"Role: {content.get('role_summary', '')}",
                f"Tone: {content.get('tone', '')}",
                "System prompt:",
                str(content.get("system_prompt", "")),
            ]
            for key, title in (("capabilities", "Capabilities"), ("out_of_scope", "Out of scope")):
                values = content.get(key) or []
                if isinstance(values, list) and values:
                    lines.append(f"{title}:\n" + "\n".join(f"- {v}" for v in values))
            standards = content.get("quality_standards") or []
            if isinstance(standards, list) and standards:
                lines.append(
                    "Quality standards:\n"
                    + "\n".join(f"- {s.get('statement', s) if isinstance(s, dict) else s}" for s in standards)
                )
            return "agent-factory-json", "\n\n".join(lines), str(content.get("name", ""))[:80]
        for key in ("system_prompt", "prompt", "instructions", "persona", "description"):
            value = content.get(key)
            if isinstance(value, str) and value.strip():
                return "json", value, str(content.get("name", ""))[:80]
    return "json", json.dumps(payload, indent=2)[:PERSONA_MAX_CHARS], ""


def parse_persona(upload: Upload) -> SeedPersona:
    text = _decode(upload.data, upload.filename).strip()
    if not text:
        raise InvalidInputError(f"{upload.filename} is empty")
    lower = upload.filename.lower()
    fmt, name = ("markdown" if lower.endswith(".md") else "text"), ""
    if lower.endswith(".json"):
        try:
            fmt, text, name = _persona_from_json(json.loads(text))
        except json.JSONDecodeError as exc:
            raise InvalidInputError(f"{upload.filename} is not valid JSON") from exc
    return SeedPersona(filename=upload.filename[:200], format=fmt, text=text[:PERSONA_MAX_CHARS], name=name)


# ── Skills ──────────────────────────────────────────────────────────────────


def _first_heading(body: str) -> str:
    for line in body.splitlines():
        if line.startswith("# "):
            return strip_tags(line[2:]).strip()[:120]
    return ""


def parse_skill_md(text: str, *, folder: str, filename: str, extra_files: dict[str, str]) -> SeedSkill:
    meta, body = split_frontmatter(text)
    warnings: list[str] = []
    raw_name = str(meta.get("name") or folder or _first_heading(body) or "imported-skill")
    try:
        name = validate_name(raw_name)
    except SkillRuleError:
        name = slugify_name(raw_name)
        warnings.append(f"Renamed '{raw_name}' to '{name}' to meet the Agent Skills naming rules.")
    if folder and folder != name:
        warnings.append(f"Folder '{folder}' does not match the skill name; exports will use '{name}/'.")
    raw_description = str(meta.get("description") or "").strip()
    if not raw_description:
        heading = _first_heading(body) or name.replace("-", " ")
        raw_description = f"{heading}. Use when asked to work on {heading.lower()}."
        warnings.append("Added a description (none was found); refine it in the editor.")
    description = fit_description(raw_description)
    if description != " ".join(raw_description.split()):
        limit = DESCRIPTION_MAX
        warnings.append(f"Shortened or cleaned the description to fit {limit} characters without XML tags.")
    if len(text) > SKILL_MAX_CHARS:
        warnings.append("SKILL.md was truncated to 60,000 characters.")
    return SeedSkill(
        name=name,
        description=description,
        title=_first_heading(body) or name.replace("-", " ").capitalize(),
        raw_markdown=text[:SKILL_MAX_CHARS],
        extra_files=extra_files,
        filename=filename[:300],
        warnings=warnings,
    )


def _skills_from_zip(upload: Upload) -> list[SeedSkill]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(upload.data))
    except zipfile.BadZipFile as exc:
        raise InvalidInputError(f"{upload.filename} is not a valid zip file") from exc
    members = [m for m in archive.infolist() if not m.is_dir() and not m.filename.startswith("__MACOSX/")]
    if sum(m.file_size for m in members) > MAX_UPLOAD_BYTES * 2:
        raise InvalidInputError(f"{upload.filename} is too large when unpacked")
    skill_files = [m for m in members if posixpath.basename(m.filename).lower() == "skill.md"]
    roots = {posixpath.dirname(m.filename) for m in skill_files}

    def owner(path: str) -> str | None:
        """The deepest skill folder containing `path` (so nested skills keep their own files)."""
        candidates = [r for r in roots if r == "" or path.startswith(f"{r}/")]
        return max(candidates, key=len) if candidates else None

    skills: list[SeedSkill] = []
    for member in skill_files:
        root = posixpath.dirname(member.filename)
        extras: dict[str, str] = {}
        for other in members:
            if other is member or owner(other.filename) != root:
                continue
            relative = posixpath.relpath(other.filename, root or ".")
            if posixpath.basename(other.filename).lower() == "skill.md" or not relative.lower().endswith(
                _TEXT_SUFFIXES
            ):
                continue
            if len(extras) < MAX_EXTRA_FILES and other.file_size <= SKILL_FILE_MAX_CHARS * 4:
                extras[relative] = _decode(archive.read(other), other.filename)[:SKILL_FILE_MAX_CHARS]
        text = _decode(archive.read(member), member.filename)
        skills.append(
            parse_skill_md(
                text,
                folder=posixpath.basename(root),
                filename=f"{upload.filename}:{member.filename}",
                extra_files=extras,
            )
        )
    if not skills:
        raise InvalidInputError(f"{upload.filename} contains no SKILL.md files")
    return skills


def parse_uploads(persona: Upload | None, skills: Iterable[Upload]) -> Seed:
    total = (len(persona.data) if persona else 0) + sum(len(s.data) for s in skills)
    if total > MAX_UPLOAD_BYTES:
        raise InvalidInputError("Uploads are larger than 20 MB in total")
    parsed: list[SeedSkill] = []
    for upload in skills:
        if upload.filename.lower().endswith(".zip"):
            parsed.extend(_skills_from_zip(upload))
        else:
            text = _decode(upload.data, upload.filename)
            stem = posixpath.splitext(posixpath.basename(upload.filename.replace("\\", "/")))[0]
            folder = "" if stem.lower() == "skill" else stem
            parsed.append(parse_skill_md(text, folder=folder, filename=upload.filename, extra_files={}))
    seen: set[str] = set()
    unique: list[SeedSkill] = []
    for candidate in parsed:
        skill = candidate
        if skill.name in seen:
            renamed = slugify_name(f"{skill.name}-{len(seen) + 1}")
            skill = skill.model_copy(
                update={
                    "name": renamed,
                    "warnings": [*skill.warnings, f"Duplicate name; renamed to '{renamed}'."],
                }
            )
        seen.add(skill.name)
        unique.append(skill)
    if len(unique) > MAX_SKILLS:
        raise InvalidInputError(f"Import at most {MAX_SKILLS} skills at a time")
    return Seed(persona=parse_persona(persona) if persona else None, skills=unique)
