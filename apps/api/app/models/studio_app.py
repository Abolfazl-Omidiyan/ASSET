"""AI Studio application-builder persistence (Phase 9C-1, additive).

Source files are content-addressed blobs deduplicated by sha256 (scoped to an
owner). A version is an immutable manifest (path -> {sha256, size}) plus the
build outcome that produced it. These tables sit alongside — never instead of —
the artifact model (`content_modules` / `content_module_versions`), which
continues to serve `kind='artifact'` projects unchanged.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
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
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)
