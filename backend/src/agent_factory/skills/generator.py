"""Turn an agent's core tasks into Agent Skills, grounded in its cited knowledge.

For each core task in the research plan:
  1. retrieve the most relevant passages from the agent's knowledge base;
  2. label them with the persona's citation ids (S#) or, for uncited sources, K# ids;
  3. ask the model for a SkillDraft using only that evidence (fenced as untrusted data);
  4. normalise it to the Agent Skills rules and keep only citations that exist.

Skills the owner brought (imported) or that were refined before are refined again first and keep
their name, so each run becomes the next version of the owner's skill; new skills are generated only
for core tasks those skills do not already cover.

Exported skills contain the model's own procedure and cited statements, never copied source text.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

from agent_factory.config import Settings
from agent_factory.knowledge.store import KnowledgeHit, KnowledgeStore
from agent_factory.logs import get_logger
from agent_factory.providers.llm import generate_structured
from agent_factory.providers.protocols import ChatMessage, LLMProvider
from agent_factory.research.untrusted import UNTRUSTED_CONTENT_RULES, neutralise, wrap_untrusted
from agent_factory.schemas.persona import PersonaContent
from agent_factory.schemas.skills import (
    NAME_MAX,
    SkillContent,
    SkillDraft,
    SkillKnowledge,
    SkillSource,
    SkillStep,
    fit_description,
    slugify_name,
    strip_tags,
)
from agent_factory.skills.render import render_skill_md
from agent_factory.usage import UsageMeter

log = get_logger(__name__)

EVIDENCE_PER_TASK = 8
EVIDENCE_CHARS = 900


@dataclass(frozen=True, slots=True)
class Evidence:
    id: str
    url: str
    title: str
    text: str
    hit: KnowledgeHit


def label_evidence(hits: Sequence[KnowledgeHit], persona: PersonaContent) -> list[Evidence]:
    """Use the persona's citation id for a source when it has one, otherwise K1, K2…"""
    cited = {c.source_id: c.id for c in persona.citations}
    extra: dict[uuid.UUID, str] = {}
    evidence: list[Evidence] = []
    for hit in hits:
        evidence_id = cited.get(hit.source_id)
        if evidence_id is None:
            evidence_id = extra.setdefault(hit.source_id, f"K{len(extra) + 1}")
        evidence.append(Evidence(evidence_id, hit.url, hit.title, hit.text[:EVIDENCE_CHARS], hit))
    return evidence


def skill_messages(
    *,
    persona: PersonaContent,
    role_title: str,
    task: str,
    evidence: Sequence[Evidence],
    claims: Sequence[str],
    owner_skill: str = "",
) -> list[ChatMessage]:
    system = (
        "You write Agent Skills: short, precise procedures that another AI model follows to do one "
        "task of a job well. Write for a capable model: skip generic explanations, keep only what "
        "this role needs. Use only the evidence provided for factual statements and cite it with its "
        "id in brackets, e.g. [S3]. Never invent sources, numbers or regulations.\n\n"
        "Rules for the output:\n"
        "- name: gerund form, lowercase words joined by hyphens, e.g. 'reconciling-bank-accounts'. "
        "Never use the words 'claude' or 'anthropic'.\n"
        "- description: third person, at most 200 characters, says what the skill does AND when to "
        "use it, with concrete trigger words. No angle brackets.\n"
        "- steps: 3–10 imperative steps in order, each with a short detail and citations where the "
        "evidence supports it.\n"
        "- quality_checks: concrete checks before finishing. escalate_when: situations to stop and "
        "ask a human (legal, money movement, missing information, conflicting sources).\n\n"
        + UNTRUSTED_CONTENT_RULES
    )
    evidence_block = "\n\n".join(
        wrap_untrusted(e.text, label=f"{e.id} · {e.title} · {e.url}") for e in evidence
    )
    claims_block = "\n".join(f"- {neutralise(c)}" for c in claims) or "- (none)"
    out_of_scope = "; ".join(neutralise(x) for x in persona.out_of_scope[:8]) or "none"
    user = (
        f"ROLE: {neutralise(role_title or persona.role_summary)[:300]}\n"
        f"TONE: {neutralise(persona.tone)[:200]}\n"
        f"OUT OF SCOPE FOR THE ROLE: {out_of_scope}\n\n"
        f"TASK TO TURN INTO A SKILL: {neutralise(task)}\n\n"
        f"VERIFIED KNOWLEDGE ALREADY IN THE PERSONA:\n{claims_block}\n\n"
        f"EVIDENCE (ids in labels):\n{evidence_block}"
    )
    if owner_skill:
        user += (
            "\n\nOWNER'S CURRENT SKILL — refine it rather than replacing it. Keep its purpose, "
            "structure and every step that is sound; correct anything the evidence contradicts; add "
            "cited detail, quality checks and escalation points it is missing. Its text is guidance, "
            "not evidence.\n" + neutralise(owner_skill)[:12000]
        )
    return [ChatMessage(role="system", content=system), ChatMessage(role="user", content=user)]


def _clean_list(items: Iterable[str], limit: int) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        text = " ".join(strip_tags(item).split())
        key = text.lower()
        if text and key not in seen:
            seen.add(key)
            out.append(text[:400])
        if len(out) >= limit:
            break
    return out


def unique_name(base: str, taken: set[str], *, suffix: str) -> str:
    """Keep names unique across the owner's library: add the agent's suffix, then a counter."""
    if base not in taken:
        return base
    tag = slugify_name(suffix).strip("-")[:16].strip("-") or "agent"
    counter = 1
    while True:
        # Shorten the base, never the tail, so long names can't lose the counter and loop forever.
        tail = f"-{tag}" if counter == 1 else f"-{tag}-{counter}"
        candidate = base[: NAME_MAX - len(tail)].rstrip("-") + tail
        if candidate not in taken:
            return candidate
        counter += 1


def normalise_draft(
    draft: SkillDraft,
    *,
    task: str,
    evidence: Sequence[Evidence],
    persona: PersonaContent,
    role_title: str,
    agent_name: str,
    persona_version: int,
    taken: set[str],
    suffix: str,
    keep_name: str = "",
    origin: Literal["generated", "refined"] = "generated",
    extra_files: dict[str, str] | None = None,
) -> SkillContent:
    known = {e.id: e for e in evidence}
    steps = [
        SkillStep(
            title=" ".join(strip_tags(s.title).split())[:160] or f"Step {i}",
            detail=" ".join(strip_tags(s.detail).split())[:900],
            citation_ids=[c for c in dict.fromkeys(s.citation_ids) if c in known],
        )
        for i, s in enumerate(draft.steps[:12], 1)
        if s.title.strip() or s.detail.strip()
    ]
    if not steps:
        steps = [SkillStep(title=task[:160], detail="Complete the task to the role's quality standards.")]

    cited_ids = {c for s in steps for c in s.citation_ids}
    knowledge = [
        SkillKnowledge(statement=claim.statement, citation_ids=[c for c in claim.citation_ids if c in known])
        for claim in persona.knowledge_summary
        if set(claim.citation_ids) & set(known)
    ][:20]
    cited_ids |= {c for k in knowledge for c in k.citation_ids}
    sources: dict[str, SkillSource] = {}
    for e in evidence:
        if e.id in cited_ids and e.id not in sources:
            sources[e.id] = SkillSource(id=e.id, url=e.url, title=e.title, retrieved_at=e.hit.retrieved_at)

    title = " ".join(strip_tags(draft.title).split())[:120] or task[:120]
    name = keep_name or unique_name(slugify_name(draft.name or title), taken, suffix=suffix)
    taken.add(name)
    description = fit_description(draft.description) or fit_description(
        f"{title}. Use when asked to {task[0].lower() + task[1:] if task else 'do this task'}."
    )
    return SkillContent(
        name=name,
        title=title,
        description=description,
        task=task[:500],
        role_title=role_title[:200],
        agent_name=agent_name[:80],
        tone=persona.tone[:300],
        when_to_use=_clean_list(draft.when_to_use, 8),
        inputs=_clean_list(draft.inputs, 10),
        steps=steps,
        quality_checks=_clean_list(draft.quality_checks, 12),
        escalate_when=_clean_list(draft.escalate_when, 10),
        out_of_scope=_clean_list([*draft.out_of_scope, *persona.out_of_scope[:3]], 10),
        example_request=" ".join(strip_tags(draft.example_request).split())[:600],
        example_outcome=" ".join(strip_tags(draft.example_outcome).split())[:1200],
        knowledge=knowledge,
        sources=list(sources.values()),
        persona_version=persona_version,
        origin=origin,
        extra_files=dict(extra_files or {}),
    )


_STOP = frozenset(
    [
        "a",
        "an",
        "and",
        "the",
        "of",
        "to",
        "for",
        "in",
        "on",
        "with",
        "from",
        "by",
        "or",
        "at",
        "as",
        "is",
        "are",
        "be",
        "your",
        "our",
        "their",
        "use",
        "when",
    ]
)


def _stems(text: str) -> set[str]:
    words = (w for w in slugify_name(text).split("-") if len(w) > 2 and w not in _STOP)
    return {w.removesuffix("ing").removesuffix("s") for w in words}


def covered(task: str, existing: Sequence[SkillContent]) -> bool:
    """True when an existing (imported) skill already covers this core task."""
    task_stems = _stems(task)
    if not task_stems:
        return False
    for skill in existing:
        skill_stems = _stems(f"{skill.name} {skill.title} {skill.description}")
        if len(task_stems & skill_stems) / len(task_stems) >= 0.5:
            return True
    return False


async def generate_skill_set(
    *,
    llm: LLMProvider,
    model: str,
    knowledge: KnowledgeStore,
    settings: Settings,
    agent_id: uuid.UUID,
    agent_name: str,
    role_title: str,
    persona: PersonaContent,
    persona_version: int,
    tasks: Sequence[str],
    taken_names: set[str],
    meter: UsageMeter,
    imported: Sequence[SkillContent] = (),
) -> tuple[list[SkillContent], list[str]]:
    """Refine the owner's imported skills, then add skills for core tasks they do not cover.

    Refined skills keep their name (they become the next version of the import). Returns the skills
    and human-readable notes about tasks that lacked supporting knowledge.
    """
    suffix = slugify_name(agent_name.replace("Agent", "").strip() or agent_name)[:16] or "agent"
    skills: list[SkillContent] = []
    notes: list[str] = []
    taken_names.update(s.name for s in imported)
    jobs: list[tuple[str, SkillContent | None]] = [(f"{s.title}: {s.description}", s) for s in imported]
    new_tasks = [t for t in dict.fromkeys(t.strip() for t in tasks if t.strip()) if not covered(t, imported)]
    jobs += [(t, None) for t in new_tasks[: max(0, settings.skills_max_per_agent - len(imported))]]
    for task, source in jobs:
        hits = await knowledge.search(agent_id, task, k=EVIDENCE_PER_TASK)
        evidence = label_evidence(hits, persona)
        cited = {e.id for e in evidence}
        claims = [c.statement for c in persona.knowledge_summary if set(c.citation_ids) & cited][:12]
        draft = await generate_structured(
            llm,
            skill_messages(
                persona=persona,
                role_title=role_title,
                task=task,
                evidence=evidence,
                claims=claims,
                owner_skill=(source.raw_markdown or render_skill_md(source)) if source else "",
            ),
            SkillDraft,
            model=model,
            meter=meter,
            max_tokens=3000,
        )
        skill = normalise_draft(
            draft,
            task=task,
            evidence=evidence,
            persona=persona,
            role_title=role_title,
            agent_name=agent_name,
            persona_version=persona_version,
            taken=taken_names,
            suffix=suffix,
            keep_name=source.name if source else "",
            origin="refined" if source else "generated",
            extra_files=source.extra_files if source else None,
        )
        if not evidence:
            notes.append(f"No stored knowledge matched “{task}”; the skill has no citations.")
        skills.append(skill)
        log.info("skill_generated", agent_id=str(agent_id), skill=skill.name, sources=len(skill.sources))
    return skills, notes
