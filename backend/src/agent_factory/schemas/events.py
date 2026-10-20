"""Event types streamed to the UI over SSE and persisted for replay."""

from __future__ import annotations

from enum import StrEnum


class EventType(StrEnum):
    RESEARCH_STARTED = "research.started"
    RESEARCH_PLAN = "research.plan"
    RESEARCH_SOURCE = "research.source"
    RESEARCH_GAP = "research.gap"
    RESEARCH_SKIPPED = "research.skipped"
    RESEARCH_COVERAGE = "research.coverage"
    RESEARCH_KNOWLEDGE_BUILT = "research.knowledge_built"
    RESEARCH_FAILED = "research.failed"
    PERSONA_SYNTHESIZED = "persona.synthesized"
    PERSONA_VALIDATED = "persona.validated"
    PERSONA_UPDATED = "persona.updated"
    GUARDRAILS_UPDATED = "guardrails.updated"
    AGENT_READY = "agent.ready"
    AGENT_STATUS = "agent.status"
    STUDY_COMPLETED = "study.completed"
    TASK_STARTED = "task.started"
    TASK_STEP = "task.step"
    TASK_VERIFICATION = "task.verification"
    TASK_APPROVAL_REQUIRED = "task.approval_required"
    TASK_COMPLETED = "task.completed"
    TASK_FAILED = "task.failed"
    BUDGET_EXCEEDED = "budget.exceeded"
    SKILLS_STARTED = "skills.started"
    SKILLS_GENERATED = "skills.generated"
    SKILLS_FAILED = "skills.failed"
