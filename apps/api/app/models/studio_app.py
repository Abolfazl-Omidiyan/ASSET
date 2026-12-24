"""AI Studio application-builder persistence (Phase 9C-1, additive).

Source files are content-addressed blobs deduplicated by sha256 (scoped to an
owner). A version is an immutable manifest (path -> {sha256, size}) plus the
build outcome that produced it. These tables sit alongside — never instead of —
the artifact model (`content_modules` / `content_module_versions`), which
continues to serve `kind='artifact'` projects unchanged.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class StudioAppFileBlob(Base):
    """One immutable source-file content, deduplicated by hash."""

    __tablename__ = "studio_app_file_blobs"

    content_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)


class StudioAppVersion(Base):
    """Immutable snapshot of one successfully built app version.

    Rows are created only after a successful build (false-success prevention:
    a failed build never reaches this table and never moves the project's
    current pointer). Restore creates a *new* row copying an old manifest,
    mirroring artifact-version semantics.
    """

    __tablename__ = "studio_app_versions"
    __table_args__ = (
        UniqueConstraint(
            "project_id", "version_number", name="uq_studio_app_versions_number"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("studio_projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    manifest_json: Mapped[str] = mapped_column(Text, nullable=False)
    template_version: Mapped[str] = mapped_column(
        String(32), nullable=False, default="vite-react-ts-1"
    )
    artifact_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    build_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="succeeded"
    )
    build_log: Mapped[str | None] = mapped_column(Text, nullable=True)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=True
    )
    # Phase T2-B2: immutable server-only grading manifest (GameV2 artifact
    # JSON incl. evaluation answer keys) + its canonical SHA-256. Never
    # served to browsers; null = version cannot be server-graded.
    grading_manifest_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    grading_manifest_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)


class StudioAppAttempt(Base):
    """One learner attempt against a published built app (Phase T2-B1).

    Deliberately separate from `attempts` (progress.Attempt): that table is
    server-side-graded answers feeding mastery. Built-app scores are
    client-reported and cannot be verified server-side (the answer key lives
    in generated code), so these rows are recorded as
    `submitted_unverified` / `client_reported_unverified` and never feed
    mastery or correctness stats.
    """

    __tablename__ = "studio_app_attempts"
    __table_args__ = (
        UniqueConstraint(
            "learner_id", "idempotency_key", name="uq_studio_app_attempts_idempotency"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    learner_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )
    project_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("studio_projects.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    app_version_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("studio_app_versions.id"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="submitted_unverified"
    )
    verification: Mapped[str] = mapped_column(
        String(40), nullable=False, default="client_reported_unverified"
    )
    client_score: Mapped[int] = mapped_column(Integer, nullable=False)
    client_max_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Phase T2-B2 server-graded totals (verification="server_graded" rows).
    server_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    server_max_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    round_results_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    payload_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)
