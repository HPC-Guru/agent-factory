"""Audit trail: tool calls, approvals, study sessions, persona edits, guardrail changes."""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from agent_factory.db.models import AuditLog


def _plain(value: Any) -> Any:
    return json.loads(
        json.dumps(
            value,
            default=lambda v: (
                str(v)
                if isinstance(v, uuid.UUID)
                else (v.isoformat() if isinstance(v, datetime) else repr(v))
            ),
        )
    )


def record_audit(
    session: AsyncSession,
    *,
    actor: str,
    action: str,
    agent_id: uuid.UUID | None = None,
    target: str = "",
    details: dict[str, Any] | None = None,
) -> None:
    """Add an audit row to the caller's transaction, so it commits or rolls back with the change."""
    session.add(
        AuditLog(
            actor=actor[:120],
            action=action[:64],
            agent_id=agent_id,
            target=target[:200],
            details=_plain(details or {}),
        )
    )
