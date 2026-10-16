"""Admin service: platform stats, user administration and LLM usage rollups."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.classroom import Classroom
from app.models.content import ContentModule
from app.models.observability import AgentRun
from app.models.progress import Attempt
from app.models.user import User
from app.schemas.admin import AdminStats, UsageRow
from app.services import audit


def _utcday_start(now: datetime | None = None) -> datetime:
    now = now or datetime.now(timezone.utc)
    return datetime(now.year, now.month, now.day, tzinfo=timezone.utc)


def _count(db: Session, model: object, *where: object) -> int:
    stmt = select(func.count()).select_from(model)
    if where:
        stmt = stmt.where(*where)
    return int(db.scalar(stmt) or 0)


def stats(db: Session) -> AdminStats:
    users_by_role = {
        role: int(count)
        for role, count in db.execute(
            select(User.role, func.count()).group_by(User.role)
        ).all()
    }
    modules_by_status = {
        st: int(count)
        for st, count in db.execute(
            select(ContentModule.status, func.count()).group_by(ContentModule.status)
        ).all()
    }
    runs_today = select(func.count()).select_from(AgentRun).where(
        AgentRun.created_at >= _utcday_start()
    )
    tokens_today = select(
        func.coalesce(func.sum(AgentRun.prompt_tokens), 0)
        + func.coalesce(func.sum(AgentRun.completion_tokens), 0)
    ).where(AgentRun.created_at >= _utcday_start())

    return AdminStats(
        total_users=_count(db, User),
        users_by_role=users_by_role,
        total_modules=_count(db, ContentModule),
        modules_by_status=modules_by_status,
        published_modules=modules_by_status.get("published", 0),
        total_attempts=_count(db, Attempt),
        total_classes=_count(db, Classroom),
        agent_runs_today=int(db.scalar(runs_today) or 0),
        tokens_today=int(db.scalar(tokens_today) or 0),
    )


def list_users(
    db: Session, *, role: str | None = None, limit: int = 50, offset: int = 0
) -> tuple[int, list[User]]:
    count_stmt = select(func.count()).select_from(User)
    stmt = select(User)
    if role:
        count_stmt = count_stmt.where(User.role == role)
        stmt = stmt.where(User.role == role)
    total = int(db.scalar(count_stmt) or 0)
    users = list(
        db.scalars(stmt.order_by(User.created_at.desc()).limit(limit).offset(offset)).all()
    )
    return total, users


def update_user(
    db: Session,
    *,
    actor: User,
    user: User,
    role: str | None = None,
    level: str | None = None,
) -> User:
    changes: dict[str, str] = {}
    if role and role != user.role:
        if user.id == actor.id and role != "admin":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Admins cannot demote their own account",
            )
        changes["role"] = f"{user.role}->{role}"
        user.role = role
    if level and level != user.level:
        changes["level"] = f"{user.level}->{level}"
        user.level = level

    if changes:
        audit.record(
            db,
            actor_id=actor.id,
            action="admin.user.updated",
            target_type="user",
            target_id=user.id,
            detail=changes,
            commit=False,
        )
    db.commit()
    db.refresh(user)
    return user


def usage_by_day(db: Session, days: int = 14) -> list[UsageRow]:
    """Agent-run counts + token usage per UTC day for the last `days` days."""
    since = _utcday_start() - timedelta(days=days - 1)
    day = func.date(AgentRun.created_at)
    rows = db.execute(
        select(
            day.label("day"),
            func.count().label("runs"),
            func.coalesce(func.sum(AgentRun.prompt_tokens), 0).label("prompt_tokens"),
            func.coalesce(func.sum(AgentRun.completion_tokens), 0).label("completion_tokens"),
        )
        .where(AgentRun.created_at >= since)
        .group_by(day)
        .order_by(day)
    ).all()
    return [
        UsageRow(
            day=str(r.day),
            runs=int(r.runs),
            prompt_tokens=int(r.prompt_tokens),
            completion_tokens=int(r.completion_tokens),
        )
        for r in rows
    ]
