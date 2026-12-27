"""Admin endpoints — platform stats, user administration, moderation, audit log.

Every route is gated by ``require_role("admin")``.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.deps import get_db, require_role
from app.models.user import User
from app.schemas.admin import (
    AdminStats,
    AdminUserList,
    AgentRunOut,
    AuditLogOut,
    ConversationMessageOut,
    UpdateUserRequest,
    UsageRow,
    UserUsageRow,
)
from app.schemas.account import PurgeResult
from app.schemas.content import ModuleOut, PublishRequest
from app.schemas.user import UserOut
from app.services import admin_service, audit, content_service, observability, research_service, retention

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/stats", response_model=AdminStats)
def get_stats(
    _admin: User = Depends(require_role("admin")), db: Session = Depends(get_db)
) -> AdminStats:
    return admin_service.stats(db)


@router.get("/users", response_model=AdminUserList)
def get_users(
    role: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
) -> AdminUserList:
    total, users = admin_service.list_users(db, role=role, limit=limit, offset=offset)
    return AdminUserList(total=total, items=[UserOut.model_validate(u) for u in users])


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    payload: UpdateUserRequest,
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
) -> UserOut:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    updated = admin_service.update_user(
        db, actor=admin, user=user, role=payload.role, level=payload.level
    )
    return UserOut.model_validate(updated)


@router.get("/modules", response_model=list[ModuleOut])
def get_modules(
    status_filter: str | None = Query(default=None, alias="status"),
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
) -> list[ModuleOut]:
    return content_service.list_modules(db, user=admin, status=status_filter)


@router.patch("/modules/{module_id}/status", response_model=ModuleOut)
def set_module_status(
    module_id: int,
    payload: PublishRequest,
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
) -> ModuleOut:
    module = content_service.set_status(db, module_id, admin, payload.status)
    audit.record(
        db,
        actor_id=admin.id,
        action="admin.module.status_changed",
        target_type="module",
        target_id=module_id,
        detail={"status": payload.status},
    )
    return module


@router.get("/usage", response_model=list[UsageRow])
def get_usage(
    days: int = Query(default=14, ge=1, le=90),
    _admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
) -> list[UsageRow]:
    return admin_service.usage_by_day(db, days=days)


@router.get("/usage/users", response_model=list[UserUsageRow])
def get_usage_by_user(
    days: int = Query(default=14, ge=1, le=90),
    _admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
) -> list[UserUsageRow]:
    """Per-user AI token usage + activity summary (user by user)."""
    return admin_service.usage_by_user(db, days=days)


@router.get("/users/{user_id}/runs", response_model=list[AgentRunOut])
def get_user_agent_runs(
    user_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
) -> list[AgentRunOut]:
    """Drilldown: the last agent steps for one user (what they did with the agent).

    Sensitive access — recorded in the audit log.
    """
    if db.get(User, user_id) is None:
        raise HTTPException(status_code=404, detail="User not found")
    runs = observability.recent_runs(db, user_id, limit=limit)
    audit.record(
        db,
        actor_id=admin.id,
        action="admin.user.runs_viewed",
        target_type="user",
        target_id=user_id,
        detail={"count": len(runs)},
    )
    return [AgentRunOut.model_validate(r) for r in runs]


@router.get("/users/{user_id}/conversations", response_model=list[ConversationMessageOut])
def get_user_conversations(
    user_id: int,
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
) -> list[ConversationMessageOut]:
    """Full chat transcript: everything one person said to the agent.

    Case-study access — itself audited (``admin.user.conversations_viewed``).
    """
    if db.get(User, user_id) is None:
        raise HTTPException(status_code=404, detail="User not found")
    messages = research_service.user_transcript(db, user_id)
    audit.record(
        db,
        actor_id=admin.id,
        action="admin.user.conversations_viewed",
        target_type="user",
        target_id=user_id,
        detail={"count": len(messages)},
    )
    return [ConversationMessageOut.model_validate(m) for m in messages]


@router.get("/research/export")
def export_research_dataset(
    anonymize: bool = Query(default=False),
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Complete participant dataset for case-study research.

    With ``?anonymize=true`` participants become stable signup-order
    pseudonyms (``P001…``) and identifying fields are dropped. Never includes
    credentials. Audited (``admin.research.exported``).
    """
    data = research_service.export_dataset(db, anonymize=anonymize)
    counts = data["meta"]["counts"]
    audit.record(
        db,
        actor_id=admin.id,
        action="admin.research.exported",
        target_type=None,
        target_id=None,
        detail={"anonymize": anonymize, "counts": counts},
    )
    return data


@router.get("/audit-logs", response_model=list[AuditLogOut])
def get_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
) -> list[AuditLogOut]:
    return [AuditLogOut.model_validate(entry) for entry in audit.recent(db, limit, offset)]


@router.post("/maintenance/purge", response_model=PurgeResult)
def run_retention_purge(
    chat_days: int | None = Query(default=None, ge=0, le=3650),
    agent_run_days: int | None = Query(default=None, ge=0, le=3650),
    job_events_days: int | None = Query(default=None, ge=0, le=3650),
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
) -> PurgeResult:
    """Delete chat/agent-run/job-event rows older than the retention window.

    Omit the query params to use the configured retention defaults.
    """
    purged = retention.purge(
        db, chat_days=chat_days, agent_run_days=agent_run_days,
        job_events_days=job_events_days,
    )
    audit.record(
        db,
        actor_id=admin.id,
        action="admin.maintenance.purged",
        target_type="retention",
        detail={
            "purged": purged, "chat_days": chat_days,
            "agent_run_days": agent_run_days, "job_events_days": job_events_days,
        },
    )
    return PurgeResult(purged=purged)
