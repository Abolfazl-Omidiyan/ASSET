"""Phase 8D: explicit learner feedback capture.

The chat UI adds 👍 / 👎 / "explain again" actions on assistant messages; this
service persists them and rolls them up for the improvement loop, which mines
repeated dissatisfaction into prompt suggestions.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.iteration import FeedbackEvent
from app.models.user import User

KINDS = ("thumb_up", "thumb_down", "explain_again")

WINDOW_DAYS = 14


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def record(
    db: Session,
    learner: User,
    *,
    kind: str,
    skill: str | None = None,
    context: dict[str, Any] | None = None,
) -> FeedbackEvent:
    if kind not in KINDS:
        raise HTTPException(status_code=422, detail=f"kind must be one of {KINDS}")
    # Context is a small dict (session id, message excerpt) — size-capped so a
    # runaway client cannot stuff arbitrary payloads into the feedback trail.
    clean_context = json.dumps(context)[:2000] if context else None
    event = FeedbackEvent(learner_id=learner.id, kind=kind, skill=skill, context=clean_context)
    db.add(event)
    db.commit()
    db.refresh(event)
    return event


def summary(db: Session) -> dict[str, Any]:
    """Counts for the last two weeks: per kind, per skill, plus recent items."""
    since = _utcnow() - timedelta(days=WINDOW_DAYS)
    rows = list(
        db.scalars(select(FeedbackEvent).where(FeedbackEvent.created_at >= since)).all()
    )
    by_kind: dict[str, int] = {k: 0 for k in KINDS}
    by_skill: dict[str, dict[str, int]] = {}
    for row in rows:
        by_kind[row.kind] = by_kind.get(row.kind, 0) + 1
        skill = row.skill or "_no_skill"
        bucket = by_skill.setdefault(skill, {"thumb_up": 0, "thumb_down": 0, "explain_again": 0})
        bucket[row.kind] = bucket.get(row.kind, 0) + 1
    recent = [
        {
            "id": row.id,
            "kind": row.kind,
            "skill": row.skill,
            "context": json.loads(row.context) if row.context else None,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows[-25:][::-1]
    ]
    return {
        "window_days": WINDOW_DAYS,
        "total": len(rows),
        "by_kind": by_kind,
        "by_skill": by_skill,
        "recent": recent,
    }


def thumbs_down_since(db: Session, days: int = WINDOW_DAYS) -> list[FeedbackEvent]:
    since = _utcnow() - timedelta(days=days)
    return list(
        db.scalars(
            select(FeedbackEvent).where(
                FeedbackEvent.kind == "thumb_down",
                FeedbackEvent.created_at >= since,
            )
        ).all()
    )


__all__ = ["KINDS", "record", "summary", "thumbs_down_since"]
