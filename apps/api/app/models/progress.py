"""Learning progress, mastery and agent memory models."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Attempt(Base):
    """One graded answer from a learner (server-side grading — fixes client grading)."""

    __tablename__ = "attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    learner_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )
    session_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    module_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("content_modules.id"), nullable=True
    )
    module_question_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("module_questions.id"), nullable=True
    )
    skill: Mapped[str | None] = mapped_column(String(100), nullable=True)
    given_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_correct: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)


class SkillMastery(Base):
    """Per-learner, per-skill mastery score (0-100) used for adaptivity.

    Also carries a lightweight spaced-repetition schedule (SM-2 style): every
    attempt sets ``interval_days``/``due_at`` so the agent can answer "what should
    this learner review today?" instead of only holding a running score.
    """

    __tablename__ = "skill_mastery"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    learner_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )
    skill: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    score: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    correct: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # --- spaced repetition ---
    interval_days: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    ease: Mapped[float] = mapped_column(Float, default=2.5, nullable=False)
    last_practiced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    due_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utcnow, onupdate=_utcnow, nullable=False
    )


class LearnerAgentMemory(Base):
    """Long-term pedagogical memory the tutor agent reads and writes."""

    __tablename__ = "learner_agent_memories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    learner_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )
    weakness_identified: Mapped[str | None] = mapped_column(Text, nullable=True)
    successful_strategy: Mapped[str | None] = mapped_column(Text, nullable=True)
    interaction_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utcnow, onupdate=_utcnow, nullable=False
    )


class AgentMemory(Base):
    """Append-only long-term memory the agent accumulates about a learner.

    ``LearnerAgentMemory`` holds the *profile* (one current weakness/strategy);
    this table is the *store* — an ever-growing log of episodes, facts,
    preferences and error patterns that the agent retrieves by
    recency × importance × relevance. Keeping the two apart lets the agent grow
    without rewriting a single row on every turn.
    """

    __tablename__ = "agent_memories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    learner_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )
    # episodic (this happened) | semantic (this is true) | preference | error
    kind: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # Optional mastery label this memory relates to ("Past Perfect", "Vocabulary").
    skill: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    importance: Mapped[int] = mapped_column(Integer, default=1, nullable=False)  # 1..5
    # Where it came from ("attempt:123", "session:abc") — for auditability.
    source_ref: Mapped[str | None] = mapped_column(String(100), nullable=True)
    tags: Mapped[str | None] = mapped_column(String(255), nullable=True)
    uses: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utcnow, nullable=False, index=True
    )
