"""Chat persistence service."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.chat import ChatHistory
from app.models.practice import PracticeQuestion
from app.schemas.agent import LessonPlan
from app.schemas.chat import ChatMessageOut, SessionSummary

# Display kinds for rich bubbles. ``kind`` on the message hints at what produced
# it, and agent turns that generated an activity link a ``quiz_group`` so their
# interactive card can be rebuilt on history reload.
KIND_TEXT = "text"
KIND_QUIZ = "quiz"
KIND_GAME = "game"
KIND_IMAGE = "image"
KIND_PLAN = "lesson_plan"


def list_sessions(db: Session, learner_id: int) -> list[SessionSummary]:
    session_ids = db.scalars(
        select(ChatHistory.session_id)
        .where(ChatHistory.learner_id == learner_id)
        .distinct()
    ).all()

    summaries: list[SessionSummary] = []
    for session_id in session_ids:
        first = db.scalar(
            select(ChatHistory)
            .where(
                ChatHistory.learner_id == learner_id,
                ChatHistory.session_id == session_id,
                ChatHistory.sender == "user",
            )
            .order_by(ChatHistory.created_at.asc())
        )
        title = (first.text[:28] + "...") if first else "Learning Thread"
        summaries.append(SessionSummary(session_id=session_id, title=title))
    return summaries


def get_history(db: Session, learner_id: int, session_id: str) -> list[ChatMessageOut]:
    from app.services import quiz_service

    rows = db.scalars(
        select(ChatHistory)
        .where(
            ChatHistory.learner_id == learner_id,
            ChatHistory.session_id == session_id,
        )
        .order_by(ChatHistory.created_at.asc())
    ).all()

    out: list[ChatMessageOut] = []
    for r in rows:
        quiz = None
        if r.sender == "agent" and r.quiz_group:
            group_rows = db.scalars(
                select(PracticeQuestion)
                .where(
                    PracticeQuestion.learner_id == learner_id,
                    PracticeQuestion.session_id == session_id,
                    PracticeQuestion.quiz_group == r.quiz_group,
                )
                .order_by(PracticeQuestion.position.asc())
            ).all()
            if group_rows:
                quiz = quiz_service.public_quiz(
                    r.quiz_title or "Interactive Practice",
                    "",
                    list(group_rows),
                    r.quiz_kind or "mcq",
                )
        plan = None
        if r.sender == "agent" and r.plan_json:
            try:
                plan = LessonPlan.model_validate_json(r.plan_json)
            except ValueError:
                plan = None  # a malformed stored plan still shows its text bubble
        out.append(
            ChatMessageOut(
                sender=("ai" if r.sender == "agent" else r.sender),
                text=r.text,
                created_at=r.created_at.isoformat() if r.created_at else None,
                kind=(r.kind or KIND_TEXT) if r.sender == "agent" else None,
                quiz=quiz,
                plan=plan,
            )
        )
    return out


def add_message(
    db: Session,
    learner_id: int,
    session_id: str,
    sender: str,
    text: str,
    *,
    kind: str | None = None,
    quiz_group: str | None = None,
    quiz_title: str | None = None,
    quiz_kind: str | None = None,
    plan_json: str | None = None,
) -> ChatHistory:
    sender = "agent" if sender in ("ai", "agent") else "user"
    message = ChatHistory(
        learner_id=learner_id,
        session_id=session_id,
        sender=sender,
        text=text,
        kind=kind,
        quiz_group=quiz_group,
        quiz_title=quiz_title,
        quiz_kind=quiz_kind,
        plan_json=plan_json,
    )
    db.add(message)
    db.commit()
    db.refresh(message)
    return message


def last_activity_kind(db: Session, learner_id: int) -> str | None:
    """The ``quiz_kind`` of the most recent generated activity, for variety.

    The planner uses this to avoid serving the same game shape twice in a row —
    the agent's memory of what it last produced is what makes the *next* choice
    feel deliberate.
    """
    row = db.scalar(
        select(ChatHistory)
        .where(
            ChatHistory.learner_id == learner_id,
            ChatHistory.sender == "agent",
            ChatHistory.quiz_group.isnot(None),
        )
        .order_by(ChatHistory.created_at.desc())
    )
    return row.quiz_kind if row else None


def new_quiz_group() -> str:
    return uuid.uuid4().hex[:16]


__all__ = [
    "KIND_TEXT",
    "KIND_QUIZ",
    "KIND_GAME",
    "KIND_IMAGE",
    "list_sessions",
    "get_history",
    "add_message",
    "recent_for_prompt",
    "last_activity_kind",
    "new_quiz_group",
]


def recent_for_prompt(db: Session, learner_id: int, session_id: str, limit: int) -> list[dict]:
    rows = db.scalars(
        select(ChatHistory)
        .where(
            ChatHistory.learner_id == learner_id,
            ChatHistory.session_id == session_id,
        )
        .order_by(ChatHistory.created_at.desc())
        .limit(limit)
    ).all()
    # Return oldest-first for the prompt.
    return [{"sender": r.sender, "text": r.text} for r in reversed(rows)]
