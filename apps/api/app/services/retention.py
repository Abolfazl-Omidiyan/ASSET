"""Data retention: purge personal/operational rows older than a cutoff.

The chat transcript and the per-step agent ledger are the two tables that grow
without bound. A periodic purge (CLI or the admin maintenance endpoint) keeps
them within the configured retention window.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.chat import ChatHistory
from app.models.observability import AgentRun
from app.models.studio_job import StudioJob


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
    now = datetime.now(UTC)
    counts: dict[str, int] = {}

    if chat_days and chat_days > 0:
        cutoff = now - timedelta(days=chat_days)
        # Never purge a message a Studio job still references
        # (studio_jobs.user_message_id is a RESTRICT foreign key); those
        # messages live and die with their project instead.
        studio_message_ids = select(StudioJob.user_message_id)
        counts["chat_messages"] = int(
            db.execute(
                delete(ChatHistory).where(
                    ChatHistory.created_at < cutoff,
                    ChatHistory.id.not_in(studio_message_ids),
                )
            ).rowcount
            or 0
        )
    if agent_run_days and agent_run_days > 0:
        cutoff = now - timedelta(days=agent_run_days)
        counts["agent_runs"] = int(
            db.execute(delete(AgentRun).where(AgentRun.created_at < cutoff)).rowcount or 0
        )

    db.commit()
    return counts
