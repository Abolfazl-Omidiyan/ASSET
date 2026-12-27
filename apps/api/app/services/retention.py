"""Data retention: purge personal/operational rows older than a cutoff.

The chat transcript, the per-step agent ledger, and Studio job events are
the tables that grow without bound. A periodic purge (CLI or the admin
maintenance endpoint) keeps them within the configured retention window.

Job-event retention: only events of *terminal* jobs (succeeded/failed/
cancelled) whose completion is older than the cutoff are deleted, in
bounded batches. Queued/running (leased), awaiting-clarification, and
recoverable jobs always keep their events; the job rows themselves (status,
result/version references) and project version pointers are untouched, so
durable status remains available after event replay expires.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.chat import ChatHistory
from app.models.observability import AgentRun
from app.models.studio_job import StudioJob, StudioJobEvent

# Terminal states whose durable outcome no longer needs live replay.
# awaiting_clarification is deliberately EXCLUDED: the job is resumable
# and its events are part of its recovery context.
_TERMINAL_JOB_STATUSES = ("succeeded", "failed", "cancelled")


def purge_job_events(
    db: Session, *, days: int | None = None, batch_size: int | None = None
) -> int:
    """Delete events of terminal jobs completed before the cutoff.

    Bounded (``batch_size`` rows per DELETE) and safe to run concurrently:
    eligibility is a pure predicate on job status/completion time, and
    queue/lease transitions move jobs *out* of the eligible set, never in.
    Returns the number of events deleted. ``days=0`` disables the purge.
    """
    days = settings.retention_job_events_days if days is None else days
    if not days or days <= 0:
        return 0
    batch = batch_size or settings.retention_job_events_batch or 1000
    batch = max(1, min(int(batch), 10000))
    cutoff = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=days)
    eligible_jobs = (
        select(StudioJob.id)
        .where(
            StudioJob.status.in_(_TERMINAL_JOB_STATUSES),
            StudioJob.completed_at.isnot(None),
            StudioJob.completed_at < cutoff,
            StudioJob.active_key.is_(None),
            StudioJob.lease_owner.is_(None),
        )
        .scalar_subquery()
    )
    total = 0
    while True:
        doomed = (
            select(StudioJobEvent.id)
            .where(StudioJobEvent.job_id.in_(eligible_jobs))
            .limit(batch)
            .scalar_subquery()
        )
        # Re-evaluate eligibility per batch inside the DELETE itself.
        result = db.execute(
            delete(StudioJobEvent).where(
                StudioJobEvent.id.in_(doomed),
                StudioJobEvent.job_id.in_(eligible_jobs),
            )
        )
        deleted = int(result.rowcount or 0)
        total += deleted
        db.commit()
        if deleted < batch:
            break
    return total


def purge(
    db: Session,
    *,
    chat_days: int | None = None,
    agent_run_days: int | None = None,
    job_events_days: int | None = None,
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
    counts["studio_job_events"] = purge_job_events(db, days=job_events_days)
    return counts
