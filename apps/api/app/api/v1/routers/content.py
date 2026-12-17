"""Teacher content generation & publishing endpoints."""

from __future__ import annotations
import json

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.core import cache
from app.core.deps import get_current_user, get_db, require_role
from app.core.config import settings
from app.models.user import User
from app.schemas.content import (
    AssessmentAttemptOut,
    AssessmentResultOut,
    AssessmentStartOut,
    AssessmentStartRequest,
    AssessmentSubmitRequest,
    GameRoundResult,
    GameRoundSubmission,
    ModuleOut,
    PublishRequest,
    PublicActivityResponse,
)
from app.schemas.requirements import (
    RequirementsAnalyzeRequest,
    RequirementsAnalyzeResponse,
)
from app.schemas.editing import (
    EditPreviewRequest,
    EditPreviewResponse,
    EditApplyRequest,
    EditApplyResponse,
)
from app.services import (
    content_service,
    game_service,
)
from app.services.artifact_projection import learner_safe_artifact

router = APIRouter(prefix="/content", tags=["content"])


@router.post("/requirements/analyze", response_model=RequirementsAnalyzeResponse)
def analyze_requirements(
    payload: RequirementsAnalyzeRequest,
    teacher: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
) -> RequirementsAnalyzeResponse:
    from app.agents.planner import analyze_requirements as _analyze
    brief = _analyze(
        payload.prompt,
        module_type=payload.module_type,
        proficiency_level=payload.proficiency_level,
        previous_brief=payload.previous_brief,
        answers=payload.answers,
    )
    questions = brief.clarification_questions
    status = brief.status
    return RequirementsAnalyzeResponse(
        brief=brief,
        questions=questions,
        assumptions=brief.assumptions,
        unresolved=brief.open_questions,
        status=status,
    )


@router.post("/{module_id}/edit/preview", response_model=EditPreviewResponse)
def edit_preview(
    module_id: int,
    payload: EditPreviewRequest,
    teacher: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
) -> EditPreviewResponse:
    from app.services import edit_service
    try:
        result = edit_service.preview_edit(db, module_id, teacher, payload.instruction, payload.current_version_id)
    except (ValueError, PermissionError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return EditPreviewResponse(**result)

@router.post("/{module_id}/edit/apply", response_model=EditApplyResponse)
def edit_apply(
    module_id: int,
    payload: EditApplyRequest,
    teacher: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
) -> EditApplyResponse:
    from app.services import edit_service
    try:
        result = edit_service.apply_edit(db, module_id, teacher, payload.instruction, payload.artifact, payload.expected_version_id, payload.description)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    return EditApplyResponse(**result)


@router.get("/{module_id}/versions")
def list_versions(module_id: int, teacher: User = Depends(require_role("teacher", "admin")), db: Session = Depends(get_db)):
    from app.services import version_service
    module = db.get(__import__("app.models.content", fromlist=["ContentModule"]).ContentModule, module_id)
    if module is None or (module.created_by != teacher.id and teacher.role != "admin"):
        raise HTTPException(status_code=404, detail="Module not found")
    versions = version_service.list_versions(db, module_id)
    return [{"version_number": v.version_number, "description": v.description, "created_at": v.created_at.isoformat() if v.created_at else None, "version_id": v.id} for v in versions]

@router.post("/{module_id}/versions/{version_number}/restore", response_model=ModuleOut)
def restore_version(module_id: int, version_number: int, teacher: User = Depends(require_role("teacher", "admin")), db: Session = Depends(get_db)):
    from app.services import version_service
    module = db.get(__import__("app.models.content", fromlist=["ContentModule"]).ContentModule, module_id)
    if module is None or (module.created_by != teacher.id and teacher.role != "admin"):
        raise HTTPException(status_code=404, detail="Module not found")
    try:
        version_service.restore_version(db, module_id, version_number, created_by=teacher.id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    module = db.get(__import__("app.models.content", fromlist=["ContentModule"]).ContentModule, module_id)
    db.refresh(module)
    from app.services import content_service
    return content_service._serialize(module, include_answers=True)

@router.post("/{module_id}/publish", response_model=ModuleOut)
def publish_module(module_id: int, teacher: User = Depends(require_role("teacher", "admin")), db: Session = Depends(get_db)):
    from app.services import publishing_service
    try:
        module = publishing_service.publish(db, module_id, teacher)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return content_service._serialize(module, include_answers=True)

@router.post("/{module_id}/unpublish", response_model=ModuleOut)
def unpublish_module(module_id: int, teacher: User = Depends(require_role("teacher", "admin")), db: Session = Depends(get_db)):
    from app.services import publishing_service
    try:
        module = publishing_service.unpublish(db, module_id, teacher)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return content_service._serialize(module, include_answers=True)

@router.get("/{module_id}/share")
def get_share(module_id: int, response: Response, teacher: User = Depends(require_role("teacher", "admin")), db: Session = Depends(get_db)):
    module = db.get(__import__("app.models.content", fromlist=["ContentModule"]).ContentModule, module_id)
    if module is None or (module.created_by != teacher.id and teacher.role != "admin"):
        raise HTTPException(status_code=404, detail="Module not found")
    if module.status != "published" or not module.share_token:
        raise HTTPException(status_code=400, detail="Module is not published")
    response.headers["Cache-Control"] = "no-store"
    return {"share_token": module.share_token, "published_version_id": module.published_version_id}

def _sanitize_artifact(artifact, module_type):
    """Public wrapper for the shared learner-safe artifact projection."""
    return learner_safe_artifact(artifact, module_type)

@router.get("/public/activities/{token}", response_model=PublicActivityResponse)
def public_activity(token: str, response: Response, db: Session = Depends(get_db)):
    published = content_service._published_content_by_token(db, token)
    if published is None:
        raise HTTPException(status_code=404, detail="Activity not found")
    snapshot = published.snapshot
    response.headers["Cache-Control"] = "no-store"
    return PublicActivityResponse(
        title=snapshot.title,
        module_type=snapshot.module_type,
        level=snapshot.level,
        body=snapshot.body,
        summary=snapshot.summary,
        artifact=(
            _sanitize_artifact(published.artifact, snapshot.module_type)
            if published.artifact is not None
            else None
        ),
        published_version_id=published.version_id,
    )

@router.post(
    "/public/activities/{token}/game/rounds/{round_index}/submit",
    response_model=GameRoundResult,
)
def submit_game_round(
    token: str,
    round_index: int,
    payload: GameRoundSubmission,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> GameRoundResult:
    """Evaluate one game answer against the published, server-held key.

    The share token is the capability (matching the public activity GET), so
    anonymous classroom use keeps working. The response never contains the
    expected answer: it only reports whether this attempt earned the round.
    """
    try:
        loaded = game_service.load_published_game_round(
            db, token, round_index, payload.published_version_id
        )
    except game_service.GameVersionChanged:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Game version is no longer available",
        )
    except game_service.GameUnavailable:
        # Unknown token, unpublished module and invalid round are deliberately
        # indistinguishable so the endpoint cannot be used to probe drafts.
        raise HTTPException(status_code=404, detail="Activity or round not found")

    client = request.client.host if request.client else "unknown"
    limit_key = f"game_round:{token}:{round_index}:{client}"
    if cache.is_limited(limit_key, settings.game_round_attempt_limit):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many attempts for this round.",
        )
    cache.increment(limit_key, settings.game_round_attempt_window_s)

    evaluation = game_service.evaluate_answer(loaded, payload.answer)
    response.headers["Cache-Control"] = "no-store"
    return GameRoundResult(
        round_index=round_index,
        is_correct=evaluation.is_correct,
        points_awarded=evaluation.points_awarded,
        total_rounds=loaded.total_rounds,
    )


def _assessment_attempt_out(attempt) -> AssessmentAttemptOut:
    result = None
    if attempt.result_json:
        try:
            result = AssessmentResultOut.model_validate(json.loads(attempt.result_json))
        except ValueError:
            result = None
    return AssessmentAttemptOut(
        attempt_id=attempt.id,
        status=attempt.status,
        score=attempt.score,
        result=result,
    )


@router.post("/public/activities/{token}/attempts", response_model=AssessmentStartOut)
def start_assessment_attempt(
    token: str,
    payload: AssessmentStartRequest,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AssessmentStartOut:
    from app.services import assessment_service

    response.headers["Cache-Control"] = "no-store"
    try:
        attempt = assessment_service.start_attempt(
            db, token, user.id, payload.published_version_id
        )
    except assessment_service.StalePublishedVersion as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return AssessmentStartOut(
        attempt_id=attempt.id,
        status=attempt.status,
        published_version_id=attempt.published_version_id,
    )


@router.post(
    "/assessment-attempts/{attempt_id}/submit", response_model=AssessmentAttemptOut
)
def submit_assessment(
    attempt_id: int,
    payload: AssessmentSubmitRequest,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AssessmentAttemptOut:
    from app.services import assessment_service

    response.headers["Cache-Control"] = "no-store"
    answers = [answer.model_dump() for answer in payload.answers]
    try:
        attempt = assessment_service.submit_attempt(db, attempt_id, user.id, answers)
    except assessment_service.AttemptNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return _assessment_attempt_out(attempt)


@router.get("/assessment-attempts/{attempt_id}", response_model=AssessmentAttemptOut)
def get_assessment(
    attempt_id: int,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AssessmentAttemptOut:
    from app.services import assessment_service

    response.headers["Cache-Control"] = "no-store"
    try:
        attempt = assessment_service.get_attempt(db, attempt_id, user.id)
    except assessment_service.AttemptNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return _assessment_attempt_out(attempt)

@router.get("", response_model=list[ModuleOut])
def list_content(
    response: Response,
    status_filter: str | None = None,
    mine: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ModuleOut]:
    response.headers["Cache-Control"] = "no-store"
    # Learners only ever see published modules; teachers see their own folders
    # (all statuses) plus other teachers' published modules.
    effective_status = status_filter
    only_mine = mine and current_user.role in ("teacher", "admin")
    if current_user.role == "learner":
        effective_status = "published"
    return content_service.list_modules(
        db, user=current_user, status=effective_status, only_mine=only_mine
    )


@router.get("/{module_id}", response_model=ModuleOut)
def get_content(
    module_id: int,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ModuleOut:
    response.headers["Cache-Control"] = "no-store"
    return content_service.get_module(db, module_id, user=current_user)


@router.post("/{module_id}/status", response_model=ModuleOut)
def set_status(
    module_id: int,
    payload: PublishRequest,
    teacher: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
) -> ModuleOut:
    return content_service.set_status(db, module_id, teacher, payload.status)
