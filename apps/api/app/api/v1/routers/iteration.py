"""Phase 8C endpoints: versioned prompts, policy parameters, golden evals.

Reads and controls are teacher/admin-only (the improvements dashboard);
learner-facing feedback capture lives in the ``feedback`` router.
"""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import get_db, require_role
from app.models.iteration import EvalCase
from app.models.user import User
from app.schemas.iteration import (
    DecideRequest,
    PolicyActionOut,
    PolicyOut,
    PolicyUpdate,
    PromptActionOut,
    PromptActivate,
    PromptCreate,
    PromptVersionOut,
    RunEvalsRequest,
)
from app.services import evals_service, improvement_service, iteration_service

router = APIRouter(prefix="/agents", tags=["agents:iteration"])


# --- Improvements dashboard ----------------------------------------------------

@router.get("/improvements/snapshot")
def improvements_snapshot(
    _user: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
) -> dict:
    """One call powering the improvements dashboard (prompts/policy/evals/feedback)."""
    return improvement_service.snapshot(db)


@router.post("/improvements/reflect")
def improvements_reflect(
    user: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
) -> dict:
    """Mine feedback/mastery/error signals into proposals; auto-apply safe ones."""
    return improvement_service.reflect(db, user_id=user.id)


@router.get("/improvements/proposals")
def improvements_list(
    _user: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
) -> list[dict]:
    return improvement_service.list_proposals(db)


@router.post("/improvements/decide")
def improvements_decide(
    payload: DecideRequest,
    user: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
) -> dict:
    """Apply or reject a review-gated proposal."""
    try:
        proposal = improvement_service.decide(
            db,
            proposal_id=payload.proposal_id,
            decision=payload.decision,
            template=payload.template,
            notes=payload.notes,
            user_id=user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"id": proposal.id, "status": proposal.status}


# --- Versioned prompts ---------------------------------------------------------

@router.get("/prompts", response_model=list[PromptVersionOut])
def prompts_list(
    _user: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
) -> list[PromptVersionOut]:
    """All prompt versions, including unsaved in-code defaults (id=None)."""
    return [
        PromptVersionOut(
            id=row.id,
            key=row.key,
            version=row.version,
            template=row.template,
            notes=row.notes,
            active=bool(row.active),
            created_at=row.created_at,
        )
        for row in iteration_service.registry_overview(db)
    ]


@router.post("/prompts/versions", response_model=PromptActionOut)
def prompts_create(
    payload: PromptCreate,
    user: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
) -> PromptActionOut:
    try:
        row = iteration_service.create_version(
            db,
            key=payload.key,
            template=payload.template,
            notes=payload.notes,
            activate=payload.activate,
            user_id=user.id,
        )
    except HTTPException:
        raise
    return PromptActionOut(
        id=row.id, key=row.key, version=row.version, active=bool(row.active)
    )


@router.post("/prompts/activate", response_model=PromptActionOut)
def prompts_activate(
    payload: PromptActivate,
    user: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
) -> PromptActionOut:
    try:
        row = iteration_service.activate_version(
            db, key=payload.key, version=payload.version
        )
    except HTTPException:
        raise
    return PromptActionOut(id=row.id, key=row.key, version=row.version, active=bool(row.active))


# --- Policy parameters ---------------------------------------------------------

@router.get("/policy", response_model=list[PolicyOut])
def policy_list(
    _user: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
) -> list[PolicyOut]:
    rows = iteration_service.policy_history(db)
    return [
        PolicyOut(
            id=row.id,
            version=row.version,
            params=json.loads(row.params or "{}"),
            note=row.note,
            active=bool(row.active),
            created_at=row.created_at,
        )
        for row in rows
    ]


@router.post("/policy/versions", response_model=PolicyOut)
def policy_upsert(
    payload: PolicyUpdate,
    user: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
) -> PolicyOut:
    try:
        row = iteration_service.upsert_policy(
            db,
            params=payload.params,
            note=payload.note,
            user_id=user.id,
            activate=payload.activate,
        )
    except HTTPException:
        raise
    return PolicyOut(
        id=row.id,
        version=row.version,
        params=json.loads(row.params or "{}"),
        note=row.note,
        active=bool(row.active),
        created_at=row.created_at,
    )


@router.post("/policy/activate", response_model=PolicyOut)
def policy_activate(
    payload: PolicyActionOut,
    user: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
) -> PolicyOut:
    if payload.id is None:
        raise HTTPException(status_code=422, detail="id is required")
    try:
        row = iteration_service.activate_policy(db, policy_id=payload.id, user_id=user.id)
    except HTTPException:
        raise
    return PolicyOut(
        id=row.id,
        version=row.version,
        params=json.loads(row.params or "{}"),
        note=row.note,
        active=bool(row.active),
        created_at=row.created_at,
    )


# --- Golden evals ----------------------------------------------------------------

@router.get("/evals/cases")
def evals_cases(
    _user: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
) -> list[dict]:
    evals_service.seed_cases(db)
    cases = list(db.scalars(select(EvalCase).order_by(EvalCase.id)).all())
    return [
        {
            "id": case.id,
            "name": case.name,
            "description": case.description,
            "p_level": case.p_level,
            "p_role": case.p_role,
            "input_text": case.input_text,
            "expect_kind": case.expect_kind,
            "expect_contains": json.loads(case.expect_contains or "[]"),
            "active": bool(case.active),
        }
        for case in cases
    ]


@router.post("/evals/run")
def evals_run(
    payload: RunEvalsRequest,
    user: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
) -> dict:
    """Run the golden eval suite (deterministic checks; optional LLM judge).

    A full suite makes one real model turn per case — far beyond a proxy's
    patience — so anything larger than 2 cases starts as a background batch:
    the reply is a 202 handle, and ``GET /evals/run/{batch_id}`` carries the
    progress and final results. Small explicit runs stay synchronous.
    """
    if payload.limit is not None and not 1 <= payload.limit <= 20:
        raise HTTPException(status_code=422, detail="limit must be 1..20")
    background = payload.limit is None or payload.limit > 2
    if background:
        return JSONResponse(
            status_code=202,
            content=evals_service.start_batch(
                limit=payload.limit, judge=payload.judge, user_id=user.id
            ),
        )
    return evals_service.run_evals(
        db, limit=payload.limit, judge=payload.judge, user_id=user.id
    )


@router.get("/evals/run/{batch_id}")
def evals_batch(
    batch_id: int,
    _user: User = Depends(require_role("teacher", "admin")),
) -> dict:
    """Poll a background eval batch (``status``: running | done | error)."""
    state = evals_service.batch_status(batch_id)
    if state is None:
        raise HTTPException(status_code=404, detail="unknown eval batch")
    return state


@router.get("/evals/summary")
def evals_summary(
    _user: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
) -> dict:
    return evals_service.summary(db)
