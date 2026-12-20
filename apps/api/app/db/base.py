"""Declarative base and model registry (imported by Alembic for autogenerate)."""

from __future__ import annotations

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


# Import every model module so tables register on ``Base.metadata``.
from app.models import chat, content, progress, studio_app, user  # noqa: E402,F401
