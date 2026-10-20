"""Markdown renderings of a persona: the paste-ready prompt and the knowledge digest."""

from __future__ import annotations

from collections import defaultdict

from agent_factory.schemas.persona import AutonomyLevel, Citation, Persona

_AUTONOMY = {
    AutonomyLevel.ADVISOR: "Draft and recommend only. Do not take actions outside this conversation.",
    AutonomyLevel.SUPERVISED: (
        "Ask for explicit approval before any action with effects outside this conversation."
    ),
    AutonomyLevel.FULL: "You may take allowed actions without asking, and you report what you did.",
}


def _title(domain: str) -> str:
    return domain.replace("_", " ").strip().capitalize() or "General"


def _cite(ids: list[str]) -> str:
    return f" [{', '.join(ids)}]" if ids else " (uncited — general practice)"


def render_persona_md(persona: Persona, *, role_title: str) -> str:
    """Self-contained system prompt for Claude Projects (or any LLM), with an embedded digest."""
    lines: list[str] = [
        f"# {persona.name} — {role_title}",
        "",
        f"> Exported from Agent Factory · persona v{persona.version} · "
        f"{persona.created_at.date().isoformat()}. Paste everything below into a Claude Project's "
        "custom instructions (or any LLM's system prompt).",
        "",
        "## Instructions",
        "",
        persona.system_prompt.strip(),
        "",
        f"**Tone:** {persona.tone}",
        "",
        "## What you do",
        "",
        *[f"- {c}" for c in persona.capabilities],
        "",
        "## What you decline",
        "",
        *[f"- {c}" for c in persona.out_of_scope],
        "",
        "## Operating rules",
        "",
        f"- {_AUTONOMY[persona.autonomy_level]}",
        *[f"- {rule}" for rule in persona.hard_guardrails],
        "- Cite the sources below by id (e.g. [S3]) when you rely on them. If a question goes beyond "
        "this knowledge, say so and offer to research it rather than guessing.",
        "",
    ]
    if persona.quality_standards:
        lines += ["## Quality standards", ""]
        lines += [f"- {s.statement}{_cite(s.citation_ids)}" for s in persona.quality_standards]
        lines.append("")
    lines += ["## Knowledge digest", ""]
    by_domain: dict[str, list[str]] = defaultdict(list)
    for claim in persona.knowledge_summary:
        by_domain[claim.domain].append(f"- {claim.statement}{_cite(claim.citation_ids)}")
    for domain in sorted(by_domain):
        lines += [f"### {_title(domain)}", "", *by_domain[domain], ""]
    lines += ["## Sources", ""]
    lines += [_source_line(c) for c in persona.citations]
    if persona.research_gaps:
        lines += ["", "## Known gaps (do not assume knowledge here)", ""]
        lines += [f"- {_title(g.domain)}: {g.description}" for g in persona.research_gaps[:25]]
    return "\n".join(lines).rstrip() + "\n"


def _source_line(citation: Citation) -> str:
    return (
        f"- [{citation.id}] {citation.title} — {citation.url} "
        f"({citation.source_type.value}, retrieved {citation.retrieved_at.date().isoformat()})"
    )


def render_knowledge_digest(persona: Persona, *, source_summaries: dict[str, str], role_title: str) -> str:
    """The education, organised by domain, with every claim and source cited."""
    lines = [
        f"# Knowledge digest — {persona.name} ({role_title})",
        "",
        f"Persona v{persona.version}. {len(persona.knowledge_summary)} validated claims from "
        f"{len(persona.citations)} sources.",
        "",
    ]
    by_domain: dict[str, list[str]] = defaultdict(list)
    for claim in persona.knowledge_summary:
        by_domain[claim.domain].append(f"- {claim.statement}{_cite(claim.citation_ids)}")
    used: dict[str, set[str]] = defaultdict(set)
    for claim in persona.knowledge_summary:
        used[claim.domain].update(claim.citation_ids)
    citations = {c.id: c for c in persona.citations}
    for domain in sorted(by_domain):
        lines += [f"## {_title(domain)}", "", *by_domain[domain], "", "Sources:", ""]
        for cid in sorted(used[domain], key=lambda x: int(x[1:]) if x[1:].isdigit() else 0):
            citation = citations.get(cid)
            if citation is None:
                continue
            lines.append(_source_line(citation))
            summary = source_summaries.get(cid)
            if summary:
                lines.append(f"  - Summary: {summary}")
        lines.append("")
    if persona.research_gaps:
        lines += ["## Research gaps", ""]
        lines += [f"- {_title(g.domain)} ({g.reason}): {g.description}" for g in persona.research_gaps]
    return "\n".join(lines).rstrip() + "\n"
