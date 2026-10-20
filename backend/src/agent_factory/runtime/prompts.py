"""Prompt builders for the Runtime graph."""

from __future__ import annotations

from agent_factory.providers.protocols import ChatMessage
from agent_factory.research.untrusted import UNTRUSTED_CONTENT_RULES, neutralise, wrap_untrusted
from agent_factory.runtime.catalog import TOOL_CATALOG
from agent_factory.schemas.persona import HARD_GUARDRAILS, AutonomyLevel, Guardrails, PersonaContent

_AUTONOMY_TEXT = {
    AutonomyLevel.ADVISOR: (
        "Autonomy: ADVISOR. You draft and recommend only. You never take external actions; any "
        "action you propose is presented to the human as a recommendation."
    ),
    AutonomyLevel.SUPERVISED: (
        "Autonomy: SUPERVISED. You may research freely. Every action with external side effects "
        "is shown to the human for approval before it runs."
    ),
    AutonomyLevel.FULL: (
        "Autonomy: FULL. You may take allowlisted actions within budget without per-action "
        "approval, and you report what you did."
    ),
}


def persona_system_prompt(persona: PersonaContent, guardrails: Guardrails) -> str:
    knowledge = "\n".join(
        f"- {c.statement} [{', '.join(c.citation_ids)}]" for c in persona.knowledge_summary[:30]
    )
    standards = "\n".join(f"- {s.statement}" for s in persona.quality_standards[:12])
    return "\n\n".join(
        part
        for part in (
            persona.system_prompt,
            f"Tone: {persona.tone}",
            "Capabilities:\n" + "\n".join(f"- {c}" for c in persona.capabilities),
            "Out of scope (decline and explain):\n" + "\n".join(f"- {c}" for c in persona.out_of_scope),
            f"Quality standards:\n{standards}" if standards else "",
            f"Core knowledge from your education:\n{knowledge}" if knowledge else "",
            _AUTONOMY_TEXT[guardrails.autonomy_level],
            "Non-negotiable rules:\n" + "\n".join(f"- {rule}" for rule in HARD_GUARDRAILS),
            UNTRUSTED_CONTENT_RULES,
        )
        if part
    )


def _history_block(history: list[dict[str, str]]) -> str:
    if not history:
        return ""
    lines = [f"{m['role'].upper()}: {neutralise(m['content'])[:1200]}" for m in history[-8:]]
    return "Recent conversation:\n" + "\n".join(lines) + "\n\n"


def plan_task(*, system: str, request: str, history: list[dict[str, str]]) -> list[ChatMessage]:
    return [
        ChatMessage(role="system", content=system),
        ChatMessage(
            role="user",
            content=(
                _history_block(history)
                + "Plan how you will handle the request below. Decide first whether it is within "
                "your job (capabilities) or out of scope. If out of scope, explain why in "
                "out_of_scope_reason. Otherwise give a short goal and up to 6 steps, and say "
                "whether it needs an external action (sending a message, posting to a webhook).\n\n"
                f"REQUEST:\n{neutralise(request)}"
            ),
        ),
    ]


def _tools_block(allowlist: list[str]) -> str:
    lines = []
    for name in allowlist:
        spec = TOOL_CATALOG.get(name)
        if spec is None:
            continue
        params = ", ".join(f"{k}: {v}" for k, v in spec.parameters.items())
        kind = "ACTION (external side effect)" if spec.external_side_effects else "read-only"
        lines.append(f"- {spec.name} [{kind}]: {spec.description} Args: {params}")
    return "\n".join(lines)


def evidence_block(evidence: list[dict[str, str]], *, max_chars: int = 14000) -> str:
    parts, used = [], 0
    for item in evidence:
        entry = f"[{item['id']}] {item['title']} ({item['url']})\n" + wrap_untrusted(
            item["text"], label=item["id"], max_chars=2500
        )
        if used + len(entry) > max_chars:
            break
        parts.append(entry)
        used += len(entry)
    return "\n\n".join(parts) if parts else "(no evidence gathered yet)"


def act_decision(
    *,
    system: str,
    request: str,
    goal: str,
    steps: list[str],
    allowlist: list[str],
    evidence: list[dict[str, str]],
    tool_log: list[str],
) -> list[ChatMessage]:
    read_only = [t for t in allowlist if not TOOL_CATALOG[t].external_side_effects]
    return [
        ChatMessage(role="system", content=system),
        ChatMessage(
            role="user",
            content=(
                f"REQUEST:\n{neutralise(request)}\n\nGOAL: {goal}\nPLAN:\n"
                + "\n".join(f"{i + 1}. {s}" for i, s in enumerate(steps))
                + "\n\nRead-only tools you can call now:\n"
                + _tools_block(read_only)
                + "\n\nTool calls so far:\n"
                + ("\n".join(tool_log) or "(none)")
                + "\n\nEvidence so far:\n"
                + evidence_block(evidence, max_chars=8000)
                + "\n\nDecide the next step. Call up to 3 read-only tools if you need more "
                "evidence; set ready_to_answer=true when the evidence is enough to answer well. "
                "Prefer your knowledge base; use the web for current or missing facts."
            ),
        ),
    ]


def compose_draft(
    *,
    system: str,
    request: str,
    goal: str,
    allowlist: list[str],
    evidence: list[dict[str, str]],
    history: list[dict[str, str]],
) -> list[ChatMessage]:
    external = [t for t in allowlist if TOOL_CATALOG[t].external_side_effects]
    actions = (
        "External actions you may propose (they run only after the approval step):\n" + _tools_block(external)
        if external
        else "You have no external actions available; do not propose any."
    )
    return [
        ChatMessage(role="system", content=system),
        ChatMessage(
            role="user",
            content=(
                _history_block(history) + f"REQUEST:\n{neutralise(request)}\n\nGOAL: {goal}\n\n"
                "Write the deliverable in Markdown. Cite evidence inline with its id, e.g. [E2], "
                "right after the sentence it supports. Do not state facts the evidence does not "
                "support; if something is uncertain, say so plainly. Propose external actions "
                "only if the request asks for them.\n\n"
                + actions
                + "\n\nEVIDENCE:\n"
                + evidence_block(evidence)
            ),
        ),
    ]


def extract_claims(*, draft: str, max_claims: int) -> list[ChatMessage]:
    return [
        ChatMessage(
            role="system",
            content=(
                "You split text into atomic, independently checkable factual claims. Skip "
                "opinions, advice, questions, and statements about what the writer will do."
            ),
        ),
        ChatMessage(
            role="user",
            content=(
                f"Extract at most {max_claims} of the most important factual claims from this "
                "text, each as one self-contained sentence (resolve pronouns).\n\n"
                + wrap_untrusted(draft, label="draft")
            ),
        ),
    ]


def judge_claim(*, claim: str, evidence: list[dict[str, str]]) -> list[ChatMessage]:
    return [
        ChatMessage(
            role="system",
            content=(
                "You are a rigorous fact checker. Label the claim:\n"
                "- supported: the evidence states it or directly implies it;\n"
                "- contradicted: the evidence states something incompatible with it;\n"
                "- unverifiable: the evidence neither supports nor contradicts it.\n"
                "Judge only from the evidence, not from memory. Cite the evidence ids you "
                "relied on.\n\n" + UNTRUSTED_CONTENT_RULES
            ),
        ),
        ChatMessage(
            role="user",
            content=f"CLAIM: {neutralise(claim)}\n\nEVIDENCE:\n{evidence_block(evidence, max_chars=9000)}",
        ),
    ]


def revise(
    *, system: str, request: str, draft: str, problems: str, evidence: list[dict[str, str]]
) -> list[ChatMessage]:
    return [
        ChatMessage(role="system", content=system),
        ChatMessage(
            role="user",
            content=(
                f"REQUEST:\n{neutralise(request)}\n\nYour draft:\n{draft}\n\n"
                "Fact-checking found these problems:\n"
                f"{problems}\n\n"
                "Rewrite the draft so every contradicted statement is corrected or removed, using "
                "the evidence. Keep inline evidence citations like [E3]. Return the full revised "
                "answer.\n\nEVIDENCE:\n" + evidence_block(evidence)
            ),
        ),
    ]
