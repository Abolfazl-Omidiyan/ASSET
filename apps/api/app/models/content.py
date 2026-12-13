"""Teacher-authored / agent-generated content models."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ContentModule(Base):
    """A generated lesson / quiz / game module owned by a teacher."""

    __tablename__ = "content_modules"
    __table_args__ = (
        Index("uq_content_modules_share_token", "share_token", unique=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    module_type: Mapped[str] = mapped_column(String(50), nullable=False)  # quiz|game|lesson
    level: Mapped[str] = mapped_column(String(50), nullable=False)
    topic: Mapped[str | None] = mapped_column(String(150), nullable=True)
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="draft", nullable=False)  # draft|pending|published
    # Structured, format-specific artifact (JSON). Nullable for legacy rows.
    artifact_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    current_version_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey(
            "content_module_versions.id",
            name="fk_content_modules_current_version_id",
            use_alter=True,
        ),
        nullable=True,
    )
    published_version_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey(
            "content_module_versions.id",
            name="fk_content_modules_published_version_id",
            use_alter=True,
        ),
        nullable=True,
    )
    share_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # JSON: verifier score/issues/plan captured during the agent pipeline.
    verification: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)

    questions: Mapped[list["ModuleQuestion"]] = relationship(
        back_populates="module", cascade="all, delete-orphan", order_by="ModuleQuestion.position"
    )


class ModuleQuestion(Base):
    __tablename__ = "module_questions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    module_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("content_modules.id"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    options: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON-encoded list
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    skill: Mapped[str | None] = mapped_column(String(100), nullable=True)

    module: Mapped[ContentModule] = relationship(back_populates="questions")
