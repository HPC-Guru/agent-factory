"""SKILL.md frontmatter: split an existing file, and write frontmatter in a portable form."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping

import yaml

_FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?", re.DOTALL)


def split_frontmatter(text: str) -> tuple[dict[str, object], str]:
    """Return (frontmatter mapping, body). Invalid or missing frontmatter yields ({}, text)."""
    match = _FRONTMATTER_RE.match(text)
    if not match:
        return {}, text
    try:
        data = yaml.safe_load(match.group(1)) or {}
    except yaml.YAMLError:
        return {}, text[match.end() :]
    return (data if isinstance(data, dict) else {}), text[match.end() :]


def yaml_str(value: str) -> str:
    """A YAML double-quoted scalar (JSON string syntax is valid YAML)."""
    return json.dumps(value, ensure_ascii=False)


def write_frontmatter(
    *,
    name: str,
    description: str,
    license: str = "",
    metadata: Mapping[str, str],
    extra: Mapping[str, object] | None = None,
) -> str:
    """Frontmatter with the required fields first; metadata values are always strings."""
    lines = ["---", f"name: {name}", f"description: {yaml_str(description)}"]
    if license:
        lines.append(f"license: {yaml_str(license)}")
    if extra:
        dumped = yaml.safe_dump(dict(extra), sort_keys=False, allow_unicode=True).strip()
        if dumped and dumped != "{}":
            lines.extend(dumped.splitlines())
    clean = {k: v for k, v in metadata.items() if v}
    if clean:
        lines.append("metadata:")
        lines.extend(f"  {key}: {yaml_str(value)}" for key, value in clean.items())
    lines.append("---")
    return "\n".join(lines)
