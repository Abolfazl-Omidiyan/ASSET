"""Chat persistence model."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ChatHistory(Base):
    __tablename__ = "chat_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    learner_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )
    session_id: Mapped[str] = mapped_column(
        String(100), default="main_session", index=True, nullable=False
    )
    sender: Mapped[str] = mapped_column(String(50), nullable=False)  # 'user' | 'agent'
    text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)

    # Rich-message support: what produced this bubble and (for agent turns that
    # generated a quiz/game) the practice-question group bound to it. ``kind`` is
    # a coarse display hint: "text" | "quiz" | "game" | "image"; history reloads
    # rebuild the interactive card from ``quiz_group``.
    kind: Mapped[str | None] = mapped_column(String(20), nullable=True)
    quiz_group: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    quiz_title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    quiz_kind: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # Whole lesson-plan documents the plan card can be rebuilt from on reload.
    plan_json: Mapped[str | None] = mapped_column(Text, nullable=True)
