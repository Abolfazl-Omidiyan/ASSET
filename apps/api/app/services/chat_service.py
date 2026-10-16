"""Chat persistence service."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.chat import ChatHistory
from app.schemas.chat import ChatMessageOut, SessionSummary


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
    rows = db.scalars(
        select(ChatHistory)
        .where(
            ChatHistory.learner_id == learner_id,
            ChatHistory.session_id == session_id,
        )
        .order_by(ChatHistory.created_at.asc())
    ).all()
    return [
        ChatMessageOut(
            sender=("ai" if r.sender == "agent" else r.sender),
            text=r.text,
            created_at=r.created_at.isoformat() if r.created_at else None,
        )
        for r in rows
    ]


def add_message(db: Session, learner_id: int, session_id: str, sender: str, text: str) -> ChatHistory:
    sender = "agent" if sender in ("ai", "agent") else "user"
    message = ChatHistory(learner_id=learner_id, session_id=session_id, sender=sender, text=text)
    db.add(message)
    db.commit()
    db.refresh(message)
    return message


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
