"""Teacher content generation & publishing endpoints."""

from __future__ import annotations
import json

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.agents import moderation, orchestrator
from app.agents.providers import is_configured
from app.games.game_specs import get_playable_game_spec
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
    GenerateBatchStartOut,
    GenerateBatchStatusOut,
    GenerateContentRequest,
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
    content_jobs_service,
    content_service,
    game_service,
    listening_service,
    observability,
)
from app.services.artifact_projection import learner_safe_artifact

router = APIRouter(prefix="/content", tags=["content"])


def _validate_game_selection(payload: GenerateContentRequest) -> None:
    if payload.game_type and payload.module_type != "game":
        raise HTTPException(
            status_code=400, detail="game_type is only valid for game modules"
        )
    if payload.module_type == "game" and payload.game_type:
        if get_playable_game_spec(payload.game_type) is None:
            raise HTTPException(
                status_code=400,
                detail="This game type is not supported for generation yet",
            )


@router.post(
    "/generate/batch",
    response_model=GenerateBatchStartOut,
    status_code=status.HTTP_202_ACCEPTED,
)
def generate_content_batch(
    payload: GenerateContentRequest,
    teacher: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
) -> GenerateBatchStartOut:
    """Start the pipeline as a background job (Agent Studio).

    One buffered POST of the pipeline kept the tunnel byte-silent for minutes
    and the browser spun forever (figure 11). The job answers immediately; the
    client polls `/generate/batch/{job_id}` for stage progress and the module.
    """
    _validate_game_selection(payload)
    if not is_configured():
        raise HTTPException(
            status_code=503,
            detail="No AI_API_KEY configured. Generation is unavailable.",
        )
    observability.check_ceiling(db, teacher.id)
    verdict = moderation.check(payload.prompt)
    if verdict.flagged:
        raise HTTPException(status_code=400, detail=verdict.reason)

    job = content_jobs_service.start_job(
        teacher_id=teacher.id,
        prompt=payload.prompt,
        level=payload.level,
        module_type=payload.module_type,
        length=payload.length,
        subject=payload.subject,
        game_type=payload.game_type,
    )
    return GenerateBatchStartOut(
        job_id=job["job_id"], status=job["status"], progress=job["progress"], stage=job["stage"]
    )


@router.get("/generate/batch/{job_id}", response_model=GenerateBatchStatusOut)
def generate_content_batch_status(
    job_id: str,
    teacher: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
) -> GenerateBatchStatusOut:
    state = content_jobs_service.job_status(job_id, teacher.id)
    if state is None:
        raise HTTPException(status_code=404, detail="Unknown generation job.")
    module_out: ModuleOut | None = None
    if state["module_id"] is not None:
        try:
            module = content_service.get_module(db, state["module_id"], user=teacher)
            module_out = module  # service already returns ModuleOut
        except HTTPException:  # pragma: no cover - deleted mid-poll
            module_out = None
    return GenerateBatchStatusOut(
        job_id=state["job_id"],
        status=state["status"],
        progress=state["progress"],
        stage=state["stage"],
        module_id=state["module_id"],
        module=module_out,
        error=state["error"],
    )


@router.get("/generate/batch/{job_id}/status", response_model=GenerateBatchStatusOut)
def generate_content_batch_status_light(
    job_id: str,
    teacher: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
) -> GenerateBatchStatusOut:
    state = content_jobs_service.job_status(job_id, teacher.id)
    if state is None:
        raise HTTPException(status_code=404, detail="Unknown generation job.")
    return GenerateBatchStatusOut(
        job_id=state["job_id"],
        status=state["status"],
        progress=state["progress"],
        stage=state["stage"],
        module_id=state["module_id"],
        module=None,
        error=state["error"],
    )


@router.post("/generate", response_model=ModuleOut, status_code=status.HTTP_201_CREATED)
def generate_content(
    payload: GenerateContentRequest,
    teacher: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
) -> ModuleOut:
    """Run the Planner → Generator → Verifier pipeline and persist the module."""
    _validate_game_selection(payload)
    if payload.module_type == "listening":
        # Curated audio card: the listening agent assembles it from the
        # verified public-domain catalog — deterministic, auditable, and free
        # (no LLM pipeline), so it also skips the token-cost ceiling.
        verdict = moderation.check(payload.prompt)
        if verdict.flagged:
            raise HTTPException(status_code=400, detail=verdict.reason)

        track, agent_payload = listening_service.teacher_module(
            db, level=payload.level, prompt=payload.prompt,
            length=payload.length, subject=payload.subject,
        )
        content_verdict = moderation.check_agent_payload(agent_payload)
        if content_verdict.flagged:
            raise HTTPException(
                status_code=422,
                detail=f"Generated content was rejected by moderation: {content_verdict.reason}",
            )
        return content_service.create_module(
            db,
            teacher_id=teacher.id,
            prompt=f"listening:{track.key} · {payload.prompt}",
            module_type="listening",
            level=payload.level,
            payload=agent_payload,
            confidence=0.99,
            status="pending",
            verification=listening_service.teacher_verification(track),
        )

    if payload.module_type == "video":
        verdict = moderation.check(payload.prompt)
        if verdict.flagged:
            raise HTTPException(status_code=400, detail=verdict.reason)

        from app.services import video_service
        track, agent_payload = video_service.teacher_module(
            db, level=payload.level, prompt=payload.prompt,
            length=payload.length, subject=payload.subject,
        )
        content_verdict = moderation.check_agent_payload(agent_payload)
        if content_verdict.flagged:
            raise HTTPException(
                status_code=422,
                detail=f"Generated content was rejected by moderation: {content_verdict.reason}",
            )
        return content_service.create_module(
            db,
            teacher_id=teacher.id,
            prompt=f"video:{track.key} - {payload.prompt}",
            module_type="video",
            level=payload.level,
            payload=agent_payload,
            confidence=0.99,
            status="pending",
            verification=video_service.teacher_verification(track),
        )


    observability.check_ceiling(db, teacher.id)

    verdict = moderation.check(payload.prompt)
    if verdict.flagged:
        raise HTTPException(status_code=400, detail=verdict.reason)

    outcome = orchestrator.build_module(
        prompt=payload.prompt,
        level=payload.level,
        module_type=payload.module_type,
        game_type=payload.game_type,
        on_step=observability.step_recorder(db, user_id=teacher.id, flow="content"),
    )

    # Screen the generated content before it reaches students.
    content_verdict = moderation.check_agent_payload(outcome.payload)
    if content_verdict.flagged:
        raise HTTPException(
            status_code=422,
            detail=f"Generated content was rejected by moderation: {content_verdict.reason}",
        )

    return content_service.create_module(
        db,
        teacher_id=teacher.id,
        prompt=payload.prompt,
        module_type=payload.module_type,
        level=payload.level,
        payload=outcome.payload,
        confidence=outcome.confidence,
        status="pending",
        artifact=outcome.payload.artifact,
        verification={
            "status": outcome.status,
            "score": outcome.verification.score,
            "issues": outcome.issues,
            "plan": outcome.plan.model_dump(),
        },
    )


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
        v = version_service.restore_version(db, module_id, version_number, created_by=teacher.id)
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
