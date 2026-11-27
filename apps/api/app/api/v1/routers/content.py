"""Teacher content generation & publishing endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.agents import moderation, orchestrator
from app.agents.providers import is_configured
from app.core.deps import get_current_user, get_db, require_role
from app.core.config import settings
from app.models.user import User
from app.schemas.content import (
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
    listening_service,
    observability,
)

router = APIRouter(prefix="/content", tags=["content"])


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
def get_share(module_id: int, teacher: User = Depends(require_role("teacher", "admin")), db: Session = Depends(get_db)):
    module = db.get(__import__("app.models.content", fromlist=["ContentModule"]).ContentModule, module_id)
    if module is None or (module.created_by != teacher.id and teacher.role != "admin"):
        raise HTTPException(status_code=404, detail="Module not found")
    if module.status != "published" or not module.share_token:
        raise HTTPException(status_code=400, detail="Module is not published")
    return {"share_token": module.share_token, "published_version_id": module.published_version_id}

def _sanitize_artifact(artifact, module_type):
    if not isinstance(artifact, dict):
        return None
    art = dict(artifact)
    # Remove confidential fields for quizzes/exams
    if module_type in ("quiz", "exam") or art.get("type") in ("quiz", "exam"):
        def strip(q):
            if isinstance(q, dict):
                q = dict(q)
                q.pop("answer", None)
                q.pop("explanation", None)
                q.pop("scoring", None)
                return q
            return q
        if "questions" in art and isinstance(art["questions"], list):
            art["questions"] = [strip(q) for q in art["questions"]]
        if "sections" in art and isinstance(art["sections"], list):
            for s in art["sections"]:
                if isinstance(s, dict) and "questions" in s and isinstance(s["questions"], list):
                    s["questions"] = [strip(q) for q in s["questions"]]
    return art

@router.get("/public/activities/{token}", response_model=PublicActivityResponse)
def public_activity(token: str, db: Session = Depends(get_db), response: Response = None):
    from app.models.content import ContentModule
    from app.models.content_version import ContentModuleVersion
    module = db.query(ContentModule).filter(ContentModule.share_token == token).first()
    if module is None or module.status != "published" or not module.published_version_id:
        raise HTTPException(status_code=404, detail="Activity not found")
    v = db.get(ContentModuleVersion, module.published_version_id)
    if v is None or v.module_id != module.id:
        raise HTTPException(status_code=404, detail="Activity not found")
    artifact = None
    if v.artifact_json:
        try:
            import json
            artifact = _sanitize_artifact(json.loads(v.artifact_json), module.module_type)
        except Exception:
            artifact = None
    if response is not None:
        response.headers["Cache-Control"] = "no-store"
    return PublicActivityResponse(
        title=module.title,
        module_type=module.module_type,
        level=module.level,
        body=module.body,
        summary=module.summary,
        artifact=artifact,
    )

@router.post("/public/activities/{token}/attempts")
def start_assessment_attempt(token: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.services import assessment_service
    try:
        attempt = assessment_service.start_attempt(db, token, user.id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"attempt_id": attempt.id, "status": attempt.status, "published_version_id": attempt.published_version_id}

@router.post("/assessment-attempts/{attempt_id}/submit")
def submit_assessment(attempt_id: int, payload: dict, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.services import assessment_service
    answers = payload.get("answers", []) if isinstance(payload, dict) else []
    try:
        attempt = assessment_service.submit_attempt(db, attempt_id, user.id, answers)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"attempt_id": attempt.id, "status": attempt.status, "score": attempt.score, "result": (json.loads(attempt.result_json) if attempt.result_json else None)}

@router.get("/assessment-attempts/{attempt_id}")
def get_assessment(attempt_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.services import assessment_service
    try:
        attempt = assessment_service.get_attempt(db, attempt_id, user.id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    result = json.loads(attempt.result_json) if attempt.result_json else None
    return {"attempt_id": attempt.id, "status": attempt.status, "score": attempt.score, "result": result}

@router.get("", response_model=list[ModuleOut])
def list_content(
    status_filter: str | None = None,
    mine: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ModuleOut]:
    # Learners only ever see published modules; teachers see everything.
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ModuleOut:
    return content_service.get_module(db, module_id, user=current_user)


@router.post("/{module_id}/status", response_model=ModuleOut)
def set_status(
    module_id: int,
    payload: PublishRequest,
    teacher: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
) -> ModuleOut:
    return content_service.set_status(db, module_id, teacher, payload.status)
