"""Data retention: purge personal/operational rows older than a cutoff.

The chat transcript and the per-step agent ledger are the two tables that grow
without bound. A periodic purge (CLI or the admin maintenance endpoint) keeps
them within the configured retention window.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.chat import ChatHistory
from app.models.observability import AgentRun


def purge(
    db: Session,
    *,
    chat_days: int | None = None,
    agent_run_days: int | None = None,
) -> dict[str, int]:
    """Delete rows older than the given windows. ``None`` uses the configured
    retention; pass ``0`` to skip a table."""
    chat_days = settings.retention_chat_days if chat_days is None else chat_days
    agent_run_days = (
        settings.retention_agent_run_days if agent_run_days is None else agent_run_days
    )
    now = datetime.now(timezone.utc)
    counts: dict[str, int] = {}

    if chat_days and chat_days > 0:
        cutoff = now - timedelta(days=chat_days)
        counts["chat_messages"] = int(
            db.execute(delete(ChatHistory).where(ChatHistory.created_at < cutoff)).rowcount or 0
        )
    if agent_run_days and agent_run_days > 0:
        cutoff = now - timedelta(days=agent_run_days)
        counts["agent_runs"] = int(
            db.execute(delete(AgentRun).where(AgentRun.created_at < cutoff)).rowcount or 0
        )

    db.commit()
    return counts
