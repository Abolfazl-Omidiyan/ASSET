"""Project-scoped generation and revision for AI Studio."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Literal

from sqlalchemy.orm import Session

from app.agents import moderation, orchestrator
from app.agents.llm import provider_error_code
from app.agents.requirements import RequirementState
from app.db.session import safe_rollback
from app.models.content import ContentModule
from app.models.content_version import ContentModuleVersion
from app.models.studio_project import StudioProject
from app.models.user import User
from app.schemas.requirements import GenerationBrief
from app.services import (
    chat_service,
    content_service,
    edit_service,
    listening_service,
    publication_snapshot,
    video_service,
)

logger = logging.getLogger("asset.studio")

_SUPPORTED_MODULE_TYPES = {
    "quiz",
    "game",
    "lesson",
    "reading",
    "flashcard",
    "mini_app",
}

ResultKind = Literal["clarification", "artifact", "revision", "error"]


@dataclass
class StudioGenerationResult:
    kind: ResultKind
    text: str
    message_id: int
    module_id: int | None = None
    version_id: int | None = None
    version_number: int | None = None
    artifact_kind: str | None = None
    error_code: str | None = None
    plan: dict = field(default_factory=dict)
    questions: list[dict] = field(default_factory=list)


def _save_assistant(
    db: Session, project: StudioProject, text: str, kind: str
) -> int:
    row = chat_service.add_message(
        db,
        project.owner_id,
        project.chat_session_id,
        "agent",
        text,
        kind=kind,
    )
    return row.id


def _version_info(
    db: Session, version_id: int | None
) -> tuple[int | None, int | None]:
    if version_id is None:
        return None, None
    version = db.get(ContentModuleVersion, version_id)
    if version is None:
        return version_id, None
    return version.id, version.version_number


def _safe_error(
    db: Session,
    project: StudioProject,
    text: str,
    *,
    code: str,
    plan: dict | None = None,
) -> StudioGenerationResult:
    message_id = _save_assistant(db, project, text, "studio_error")
    return StudioGenerationResult(
        kind="error",
        text=text,
        message_id=message_id,
        error_code=code,
        plan=plan or {},
    )


def _deterministic_initial(
    db: Session,
    project: StudioProject,
    brief,
    correlation_id: str | None,
    plan: dict,
) -> StudioGenerationResult:
    """Listening/video creation via the curated deterministic catalogues.

    Mirrors the former teacher sync-generation branches: no LLM pipeline,
    confidence 0.99, payload screened before persistence.
    """
    if brief.module_type == "listening":
        track, payload = listening_service.teacher_module(
            db, level=brief.proficiency_level, prompt=brief.original_request
        )
        verification = listening_service.teacher_verification(track)
        source_prompt = f"listening:{track.key} · {brief.original_request}"
    else:
        track, payload = video_service.teacher_module(
            db, level=brief.proficiency_level, prompt=brief.original_request
        )
        verification = video_service.teacher_verification(track)
        source_prompt = f"video:{track.key} - {brief.original_request}"

    content_verdict = moderation.check_agent_payload(payload)
    if content_verdict.flagged:
        return _safe_error(
            db,
            project,
            "The generated content was rejected by moderation and was not saved.",
            code="moderation_rejected",
            plan=plan,
        )

    if correlation_id:
        source_prompt = f"[studio:{correlation_id}] {source_prompt}"
    created = content_service.create_module(
        db,
        teacher_id=project.owner_id,
        prompt=source_prompt,
        module_type=brief.module_type,
        level=brief.proficiency_level,
        payload=payload,
        confidence=0.99,
        status="pending",
        verification=verification,
    )
    project.content_module_id = created.id
    db.commit()

    version_id, version_number = _version_info(db, created.current_version_id)
    summary = (
        f"Generated a {brief.module_type} artifact for this project. "
        f"Version {version_number or version_id or 'initial'} is ready in the preview."
    )
    message_id = _save_assistant(db, project, summary, "studio_artifact")
    return StudioGenerationResult(
        kind="artifact",
        text=summary,
        message_id=message_id,
        module_id=created.id,
        version_id=version_id,
        version_number=version_number,
        artifact_kind=brief.module_type,
        plan=plan,
    )


def _initial_generation(
    db: Session,
    project: StudioProject,
    actor: User,
    text: str,
    correlation_id: str | None,
) -> StudioGenerationResult:
    prompt_verdict = moderation.check(text)
    if prompt_verdict.flagged:
        return _safe_error(
            db,
            project,
            "That request was flagged by content moderation and was not generated.",
            code="moderation_rejected",
        )
    # Persistent requirement state: each message updates the project's
    # accumulated state instead of being analysed in isolation. Extraction is
    # deterministic, so information the user already supplied can never be
    # "forgotten" and the same question cannot be asked twice.
    state = RequirementState.from_json(project.requirements_json).merge(text)
    plan = {
        "title": (state.objective.splitlines()[0] if state.objective else text)[:80],
        "module_type": state.effective_type() or "pending",
        "level": state.effective_level(),
        "status": "ready" if state.is_ready() else "needs_clarification",
    }

    if not state.is_ready():
        # One focused question, bounded: after two rounds we proceed with
        # documented defaults rather than repeating the question forever.
        if state.clarification_rounds >= 2:
            state.approved_defaults = True
        else:
            state.clarification_rounds += 1
            question = state.next_question()
            state.last_question = question
            project.requirements_json = state.to_json()
            db.commit()
            clarification = "I need one more detail before generating: " + (question or "")
            message_id = _save_assistant(
                db, project, clarification, "studio_clarification"
            )
            return StudioGenerationResult(
                kind="clarification",
                text=clarification,
                message_id=message_id,
                plan=plan,
                questions=[{"id": "artifact_type", "question": question, "optional": False}],
            )

    project.requirements_json = state.to_json()
    db.commit()

    module_type = state.effective_type()
    level = state.effective_level()
    generation_prompt = state.generation_prompt()
    brief = GenerationBrief(
        title=plan["title"],
        original_request=generation_prompt,
        proficiency_level=level,
        module_type=module_type,
        status="ready",
    )
    if module_type in ("listening", "video"):
        return _deterministic_initial(db, project, brief, correlation_id, plan)
    if module_type not in _SUPPORTED_MODULE_TYPES:
        return _safe_error(
            db,
            project,
            f"The requested format '{module_type}' is not supported in AI Studio yet.",
            code="unsupported_format",
            plan=plan,
        )

    outcome = orchestrator.build_module(
        prompt=generation_prompt,
        level=level,
        module_type=module_type,
    )
    content_verdict = moderation.check_agent_payload(outcome.payload)
    if content_verdict.flagged:
        return _safe_error(
            db,
            project,
            "The generated content was rejected by moderation and was not saved.",
            code="moderation_rejected",
            plan=plan,
        )
    if not outcome.verification.passed:
        return _safe_error(
            db,
            project,
            "I could not produce a verified artifact from that request. "
            "Please make the learning goal or format more specific.",
            code="verification_failed",
            plan=plan,
        )

    source_prompt = (
        f"[studio:{correlation_id}] {generation_prompt}"
        if correlation_id
        else generation_prompt
    )
    created = content_service.create_module(
        db,
        teacher_id=project.owner_id,
        prompt=source_prompt,
        module_type=module_type,
        level=level,
        payload=outcome.payload,
        confidence=outcome.confidence,
        status="pending",
        verification={
            "status": outcome.status,
            "score": outcome.verification.score,
            "issues": outcome.issues,
            "plan": outcome.plan.model_dump(),
        },
        artifact=outcome.payload.artifact,
    )
    project.content_module_id = created.id
    db.commit()

    version_id, version_number = _version_info(db, created.current_version_id)
    summary = (
        f"Generated a {module_type} artifact for this project. "
        f"Version {version_number or version_id or 'initial'} is ready in the preview."
    )
    message_id = _save_assistant(db, project, summary, "studio_artifact")
    return StudioGenerationResult(
        kind="artifact",
        text=summary,
        message_id=message_id,
        module_id=created.id,
        version_id=version_id,
        version_number=version_number,
        artifact_kind=module_type,
        plan=plan,
    )


def _revision(
    db: Session,
    project: StudioProject,
    actor: User,
    text: str,
    correlation_id: str | None,
) -> StudioGenerationResult:
    module = db.get(ContentModule, project.content_module_id)
    if (
        module is None
        or module.created_by != project.owner_id
        or module.current_version_id is None
    ):
        return _safe_error(
            db,
            project,
            "The linked artifact is unavailable or no longer belongs to this project.",
            code="artifact_unavailable",
        )

    prompt_verdict = moderation.check(text)
    if prompt_verdict.flagged:
        return _safe_error(
            db,
            project,
            "That revision was flagged by content moderation and was not applied.",
            code="moderation_rejected",
        )

    preview = edit_service.preview_edit(
        db,
        module.id,
        actor,
        text,
        module.current_version_id,
    )
    if not preview.get("validation_ok") or preview.get("issues"):
        return _safe_error(
            db,
            project,
            "I could not prepare a safe revision. Please rephrase the requested change.",
            code="revision_preview_failed",
        )

    proposed = preview.get("proposed_artifact")
    if not isinstance(proposed, dict):
        return _safe_error(
            db,
            project,
            "The revision did not produce a valid artifact.",
            code="invalid_revision",
        )
    current = json.loads(module.artifact_json) if module.artifact_json else {}
    if proposed == current:
        clarification = (
            "That instruction did not change the artifact. What exactly should "
            "be added, removed or rewritten?"
        )
        message_id = _save_assistant(
            db, project, clarification, "studio_clarification"
        )
        return StudioGenerationResult(
            kind="clarification", text=clarification, message_id=message_id
        )

    try:
        publication_snapshot.validate_artifact_for_module(
            module.module_type, proposed
        )
    except ValueError:
        return _safe_error(
            db,
            project,
            "The proposed revision failed artifact validation and was not applied.",
            code="invalid_revision",
        )

    try:
        applied = edit_service.apply_edit(
            db,
            module.id,
            actor,
            text,
            proposed,
            expected_version_id=preview.get("current_version_id"),
            description=(
                f"studio:{correlation_id}: {text[:80]}"
                if correlation_id
                else text[:100]
            ),
        )
    except ValueError:
        return _safe_error(
            db,
            project,
            "The artifact changed while the revision was being prepared. "
            "Please retry with the latest version.",
            code="version_conflict",
        )

    db.refresh(module)
    version_id = applied.get("version_id")
    version_number = applied.get("version_number")
    summary = (
        f"Revised the artifact. Version {version_number or version_id} is ready "
        "in the preview; earlier versions remain available."
    )
    message_id = _save_assistant(db, project, summary, "studio_revision")
    return StudioGenerationResult(
        kind="revision",
        text=summary,
        message_id=message_id,
        module_id=module.id,
        version_id=version_id,
        version_number=version_number,
        artifact_kind=module.module_type,
    )


def process_message(
    db: Session,
    project: StudioProject,
    actor: User,
    text: str,
    *,
    correlation_id: str | None = None,
) -> StudioGenerationResult:
    """Generate or revise once, persisting exactly one safe outcome.

    Caller must already own the project (or be an admin) and have persisted the
    user message. Exceptions are converted into a persisted, safe error result.
    """
    try:
        if project.content_module_id is None:
            return _initial_generation(db, project, actor, text, correlation_id)
        return _revision(db, project, actor, text, correlation_id)
    except Exception as exc:
        # Never let a desynchronized connection's rollback failure mask the
        # original error: invalidate it so the pool cannot reuse it.
        safe_rollback(db)
        logger.exception(
            "Studio generation failed",
            extra={"project_id": project.id, "error_code": provider_error_code(exc)},
        )
        if provider_error_code(exc) == "provider_capacity":
            # The provider is temporarily saturated - an honest, recoverable
            # message beats a generic failure.
            return _safe_error(
                db,
                project,
                "The AI provider is at capacity right now. Please retry in a moment.",
                code="provider_capacity",
            )
        return _safe_error(
            db,
            project,
            "The Studio agent could not complete that request. Please try again.",
            code="generation_failed",
        )
