from __future__ import annotations
from datetime import datetime, timezone
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base

def _utcnow():
    return datetime.now(timezone.utc)

class ContentModuleVersion(Base):
    __tablename__ = "content_module_versions"
    __table_args__ = (UniqueConstraint("module_id", "version_number", name="uq_module_version"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    module_id: Mapped[int] = mapped_column(Integer, ForeignKey("content_modules.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    artifact_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Immutable learner-visible metadata/question snapshot (Phase 1D).
    snapshot_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)