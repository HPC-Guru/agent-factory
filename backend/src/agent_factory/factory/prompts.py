"""Prompt builders for the Factory graph. Untrusted web content is always delimited."""

from __future__ import annotations

from agent_factory.providers.protocols import ChatMessage
from agent_factory.research.untrusted import UNTRUSTED_CONTENT_RULES, neutralise, wrap_untrusted
from agent_factory.schemas.research import ResearchPlan

_RESEARCHER = (
    "You are the research director of Agent Factory. You plan and evaluate research that "
    "educates an AI agent to do a specific job well, using only lawful, publicly accessible "
    "sources. You are precise and concrete, and you never invent facts."
)


def analyze_job(
    *,
    job_description: str,
    agent_name: str,
    max_domains: int,
    queries_per_domain: int,
    owner_material: str = "",
) -> list[ChatMessage]:
    owner = (
        "\n\nThe owner supplied existing material for this agent. Make sure core_tasks include "
        "the task behind every existing skill, and that the domains and queries research them. "
        "Treat it as guidance about the job, not as facts.\n\n" + neutralise(owner_material)
        if owner_material
        else ""
    )
    return [
        ChatMessage(role="system", content=_RESEARCHER),
        ChatMessage(
            role="user",
            content=(
                f"An agent named {agent_name} will be hired for the job below. Produce a research "
                "plan that would make it an expert at this job.\n\n"
                f"Return between 3 and {max_domains} knowledge domains. Always include one domain "
                "for quality standards and regulations that govern this work, and one for "
                "competitors or best-in-class practitioners (their public offerings, methods, and "
                "published guidance). For each domain give "
                f"{queries_per_domain} specific web search queries that would find manuals, "
                "SOPs, how-to guides, official documentation, or standards. Queries must be "
                "concrete (name tools, standards, document types), never generic.\n\n"
                "Priority: 1 = essential to doing the job, 2 = important, 3 = useful.\n\n"
                f"JOB DESCRIPTION:\n{neutralise(job_description)}{owner}"
            ),
        ),
    ]


def analyze_topic(
    *,
    topic: str,
    role_title: str,
    role_summary: str,
    queries_per_domain: int,
) -> list[ChatMessage]:
    return [
        ChatMessage(role="system", content=_RESEARCHER),
        ChatMessage(
            role="user",
            content=(
                f"The agent works as: {role_title}. {role_summary}\n\n"
                f"Its operator asked it to study this topic: {neutralise(topic)}\n\n"
                "Produce a research plan scoped strictly to that topic as it applies to this "
                "role: 1 to 2 knowledge domains, each with "
                f"{queries_per_domain} specific search queries. Keep core_tasks to the tasks the "
                "topic affects. Leave competitors empty unless the topic is about competitors."
            ),
        ),
    ]


def source_notes(
    *,
    role_title: str,
    domain_name: str,
    domain_description: str,
    query: str,
    url: str,
    title: str,
    text: str,
    max_chars: int,
) -> list[ChatMessage]:
    return [
        ChatMessage(
            role="system",
            content=(
                "You extract reference notes for an AI agent's knowledge base. Write notes in "
                "your own words (paraphrase); quote verbatim only in `excerpts`, at most 3 short "
                "quotes of under 300 characters each. Never copy long passages. If the page is "
                "not about the domain, set relevant=false and leave the rest empty.\n\n"
                + UNTRUSTED_CONTENT_RULES
            ),
        ),
        ChatMessage(
            role="user",
            content=(
                f"Role being learned: {role_title}\n"
                f"Knowledge domain: {domain_name} — {domain_description}\n"
                f"Search query: {query}\n"
                f"Page title: {neutralise(title)}\n\n"
                "Extract a summary (2–4 sentences) and up to 8 key points that a practitioner "
                "would rely on: procedures, thresholds, definitions, requirements, tools, common "
                "mistakes. Each key point must be a standalone factual statement.\n\n"
                + wrap_untrusted(text, label=url, max_chars=max_chars)
            ),
        ),
    ]


def coverage(
    *,
    role_title: str,
    domain_name: str,
    domain_description: str,
    notes_digest: str,
) -> list[ChatMessage]:
    return [
        ChatMessage(role="system", content=_RESEARCHER + "\n\n" + UNTRUSTED_CONTENT_RULES),
        ChatMessage(
            role="user",
            content=(
                f"Role: {role_title}\nDomain: {domain_name} — {domain_description}\n\n"
                "Below are the notes gathered so far for this domain. Score coverage from 0 to 1: "
                "how well would these notes let a practitioner do the work in this domain? "
                "List the missing topics, and up to 3 concrete search queries that would fill "
                "the biggest gaps.\n\n" + wrap_untrusted(notes_digest, label=f"notes for {domain_name}")
            ),
        ),
    ]


def synthesize_persona(
    *,
    plan: ResearchPlan,
    job_description: str,
    agent_name: str,
    evidence: str,
    owner_persona: str = "",
) -> list[ChatMessage]:
    owner = (
        "\n\nOWNER'S EXISTING PERSONA. It is authoritative for mission, tone, method, scope and "
        "rules: keep its intent and wording where it is sound, refine it with what the research "
        "shows, and carry its out-of-scope rules over. It is NOT evidence: factual claims still "
        "need evidence ids.\n" + neutralise(owner_persona)[:12000]
        if owner_persona
        else ""
    )
    return [
        ChatMessage(
            role="system",
            content=(
                "You write the persona for an AI agent from its research. Every factual "
                "statement in knowledge_summary and quality_standards must cite the evidence ids "
                "(like S3) that directly support it. Do not state anything the evidence does not "
                "support. The system_prompt defines behaviour, scope, method, and tone; keep "
                "factual claims out of it (they belong in knowledge_summary).\n\n" + UNTRUSTED_CONTENT_RULES
            ),
        ),
        ChatMessage(
            role="user",
            content=(
                f"Agent name: {agent_name}\nRole: {plan.role_title}\n"
                f"Job description:\n{neutralise(job_description)}\n\n"
                f"Core tasks: {'; '.join(plan.core_tasks)}\n"
                f"Common failure modes: {'; '.join(plan.common_failure_modes) or 'n/a'}\n\n"
                "Write:\n"
                "- role_summary: 2–3 sentences.\n"
                f"- system_prompt: second person ('You are {agent_name}, ...'), covering mission, "
                "how to approach tasks step by step, how to cite sources, what to do when unsure "
                "(say so and offer to research), and explicit refusals for out-of-scope work.\n"
                "- tone: one sentence describing voice and register.\n"
                "- capabilities: concrete things this agent can do.\n"
                "- out_of_scope: things it must decline or hand back to a human.\n"
                "- quality_standards: standards its work must meet, each with citation_ids.\n"
                "- knowledge_summary: 8–30 atomic facts a practitioner relies on, each with a "
                "domain key and citation_ids.\n\n"
                f"EVIDENCE:\n{evidence}{owner}"
            ),
        ),
    ]


def study_delta(
    *,
    agent_name: str,
    role_summary: str,
    topic: str | None,
    known_claims: list[str],
    evidence: str,
) -> list[ChatMessage]:
    focus = f"the topic '{neutralise(topic)}'" if topic else "the agent's whole field (refresh)"
    known = "\n".join(f"- {c}" for c in known_claims[:60]) or "- (none)"
    return [
        ChatMessage(
            role="system",
            content=(
                "You update an AI agent's education with newly researched evidence. Add only "
                "facts that the new evidence directly supports, each citing evidence ids. Do not "
                "repeat facts the agent already knows.\n\n" + UNTRUSTED_CONTENT_RULES
            ),
        ),
        ChatMessage(
            role="user",
            content=(
                f"Agent: {agent_name}. {role_summary}\nStudy focus: {focus}.\n\n"
                f"Already known:\n{known}\n\n"
                "Return learned_summary (what changed, 2–5 sentences, written to the operator), "
                "new_knowledge (atomic facts with domain and citation_ids), new_capabilities, "
                "and new_quality_standards (with citation_ids).\n\n"
                f"NEW EVIDENCE:\n{evidence}"
            ),
        ),
    ]


def claim_support(*, claims: list[str], evidence: str) -> list[ChatMessage]:
    numbered = "\n".join(f"{i}. {neutralise(c)}" for i, c in enumerate(claims))
    return [
        ChatMessage(
            role="system",
            content=(
                "You are a strict fact checker. A claim is supported only if the cited evidence "
                "states it or directly implies it. Plausible but unstated claims are NOT "
                "supported.\n\n" + UNTRUSTED_CONTENT_RULES
            ),
        ),
        ChatMessage(
            role="user",
            content=(
                "For each numbered claim, return {index, supported, rationale}.\n\n"
                f"CLAIMS:\n{numbered}\n\nCITED EVIDENCE:\n{evidence}"
            ),
        ),
    ]
