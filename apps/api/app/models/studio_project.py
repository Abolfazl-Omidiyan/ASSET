"""Persistent AI Studio project linked to one content module and chat session."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class StudioProject(Base):
    __tablename__ = "studio_projects"
    __table_args__ = (
        UniqueConstraint(
            "content_module_id", name="uq_studio_projects_content_module_id"
        ),
        UniqueConstraint(
            "chat_session_id", name="uq_studio_projects_chat_session_id"
        ),
        UniqueConstraint(
            "app_share_token", name="uq_studio_projects_app_share_token"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    owner_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )
    # Nullable until the project has generated or linked its first artifact.
    # RESTRICT (the default) prevents deleting content still owned by a project.
    content_module_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("content_modules.id"), nullable=True
    )
    # Phase 9C-1: 'artifact' (existing pipeline) or 'app' (builder pipeline).
    # Additive with a Python-side default so pre-migration rows stay artifacts.
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="artifact")
    current_app_version_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey(
            "studio_app_versions.id",
            name="fk_studio_projects_current_app_version_id",
            use_alter=True,
        ),
        nullable=True,
    )
    # Phase T2-A built-app publication: immutable published version pointer +
    # capability share token (same convention as ContentModule.share_token).
    # Both null = unpublished; clearing them revokes public access instantly.
    published_app_version_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey(
            "studio_app_versions.id",
            name="fk_studio_projects_published_app_version_id",
            use_alter=True,
        ),
        nullable=True,
    )
    app_share_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    chat_session_id: Mapped[str] = mapped_column(String(100), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="draft", nullable=False)
    # Accumulated requirement state (JSON) for the clarification policy.
    # Nullable so existing rows migrate without a backfill.
    requirements_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utcnow, onupdate=_utcnow, nullable=False
    )

    @property
    def requirements(self) -> dict | None:
        """Parsed requirement state (owner-scoped observability for the UI).

        Read-only: the decision logic always works from ``requirements_json``.
        """
        if not self.requirements_json:
            return None
        try:
            parsed = json.loads(self.requirements_json)
        except (TypeError, ValueError):
            return None
        return parsed if isinstance(parsed, dict) else None
