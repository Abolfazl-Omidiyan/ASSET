"""Agent observability + per-user cost ceilings.

Every agent step is recorded in ``agent_runs``. ``billable`` marks the steps that
consumed a real LLM call, and those are the ones counted against the per-user,
per-day quota (``MAX_DAILY_AGENT_CALLS``).
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.observability import AgentRun


def _utcday_start() -> datetime:
    now = datetime.now(timezone.utc)
    return datetime(now.year, now.month, now.day, tzinfo=timezone.utc)


# AgentRun.flow values owned by each LLM surface. Companion chat records
# flow="tutor"; Studio generation records flow="studio" (see
# studio_generation_service). "chat" is a historical alias for tutor runs.
SURFACE_FLOWS: dict[str, tuple[str, ...]] = {
    "companion": ("tutor", "chat"),
    "studio": ("studio",),
}


def _surface_flows(surface: str | None) -> tuple[str, ...] | None:
    if surface is None:
        return None
    if surface not in SURFACE_FLOWS:
        raise ValueError(f"Unknown LLM surface {surface!r}.")
    return SURFACE_FLOWS[surface]


def _ceiling_for(surface: str | None) -> int:
    """Per-surface ceiling, falling back to the legacy shared ceiling."""
    if surface == "studio" and settings.studio_max_daily_agent_calls > 0:
        return settings.studio_max_daily_agent_calls
    if surface == "companion" and settings.companion_max_daily_agent_calls > 0:
        return settings.companion_max_daily_agent_calls
    return settings.max_daily_agent_calls


def usage_today(db: Session, user_id: int, surface: str | None = None) -> int:
    """Billable model requests today for a user, optionally per surface."""
    flows = _surface_flows(surface)
    stmt = (
        select(func.count())
        .select_from(AgentRun)
        .where(
            AgentRun.user_id == user_id,
            AgentRun.billable == 1,
            AgentRun.created_at >= _utcday_start(),
        )
    )
    if flows is not None:
        stmt = stmt.where(AgentRun.flow.in_(flows))
    return db.scalar(stmt) or 0


def check_ceiling(
    db: Session, user_id: int, surface: str | None = None
) -> None:
    """Raise 429 when today's budget for ``surface`` (or overall) is spent.

    With ``surface`` given, only that surface's recorded usage counts and
    only its ceiling applies — exhausting Companion never blocks Studio
    and vice versa. Without it, legacy shared-ceiling behaviour is kept.
    """
    _surface_flows(surface)  # validate surface eagerly
    limit = _ceiling_for(surface)
    if limit <= 0:
        return
    if usage_today(db, user_id, surface=surface) >= limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Daily AI generation limit reached. Please try again tomorrow.",
        )


def record_run(
    db: Session,
    *,
    user_id: int | None,
    flow: str,
    step: str,
    agent: str,
    status_: str = "ok",
    latency_ms: int = 0,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    module_id: int | None = None,
    billable: bool = True,
    detail: dict[str, Any] | None = None,
) -> AgentRun:
    run = AgentRun(
        user_id=user_id,
        flow=flow,
        step=step,
        agent=agent,
        status=status_,
        latency_ms=latency_ms,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        module_id=module_id,
        billable=1 if billable else 0,
        detail=json.dumps(detail) if detail else None,
    )
    db.add(run)
    # No refresh and no post-commit expiry: one avoidable SELECT per agent
    # step, while the returned row stays readable after the session closes.
    from app.db.session import commit_keep_state

    commit_keep_state(db)
    return run


def step_recorder(
    db: Session,
    *,
    user_id: int | None,
    flow: str,
    module_id: int | None = None,
    surface: str | None = None,
):
    """Return an ``on_step`` callback bound to a DB session.

    Each emitted step becomes one AgentRun row, so a Studio pipeline turn
    (plan/generate/verify) records one row per model-requesting step.
    """
    _surface_flows(surface)

    def _record(step: dict[str, Any]) -> None:
        record_run(
            db,
            user_id=user_id,
            flow=flow,
            step=str(step.get("step", "step")),
            agent=str(step.get("agent", flow)),
            status_=str(step.get("status", "ok")),
            latency_ms=int(step.get("latency_ms", 0) or 0),
            prompt_tokens=int(step.get("prompt_tokens", 0) or 0),
            completion_tokens=int(step.get("completion_tokens", 0) or 0),
            module_id=module_id,
            billable=bool(step.get("billable", True)),
            detail={"surface": surface} if surface else None,
        )

    return _record


def recent_runs(db: Session, user_id: int, limit: int = 50) -> list[AgentRun]:
    # id breaks created_at ties deterministically (rapid successive runs
    # can share a timestamp; ordering by timestamp alone is undefined).
    return list(
        db.scalars(
            select(AgentRun)
            .where(AgentRun.user_id == user_id)
            .order_by(AgentRun.created_at.desc(), AgentRun.id.desc())
            .limit(limit)
        ).all()
    )


def next_utc_midnight() -> datetime:
    return _utcday_start() + timedelta(days=1)
