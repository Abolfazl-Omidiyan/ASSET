"""Project-scoped generation and revision for AI Studio."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Literal

import httpx
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.agents import moderation, orchestrator
from app.agents.llm import provider_error_code
from app.agents.requirements import (
    RequirementState,
    decide_action,
    platform_notes,
    select_game_type,
)
from app.db.session import safe_rollback
from app.models.content import ContentModule, ModuleQuestion
from app.models.content_version import ContentModuleVersion
from app.models.studio_project import StudioProject
from app.models.user import User
from app.schemas.requirements import GenerationBrief
from app.services import (
    chat_service,
    content_service,
    edit_service,
    listening_service,
    observability,
    publication_snapshot,
    version_service,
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

ResultKind = Literal[
    "clarification", "artifact", "revision", "unchanged", "error"
]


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


_PROVIDER_MESSAGES = {
    "provider_capacity": "The AI provider is at capacity right now. Please retry in a moment.",
    "provider_rate_limited": "The AI provider has rate-limited this request. Please retry in a moment.",
    "provider_timeout": "The AI provider timed out. Please retry.",
    "provider_unavailable": "The AI provider is temporarily unavailable. Please retry.",
    "provider_invalid_response": "The AI provider returned an invalid response. Please retry.",
}

_CAPACITY_MARKERS = ("queue max_wait", "max_wait_ms", "at capacity", "overloaded")


def _exception_chain(exc: BaseException):
    """The exception and its cause/context chain, without cycles."""
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        yield current
        current = current.__cause__ or current.__context__


def _chain_text(exc: BaseException) -> str:
    return " ".join(str(current) for current in _exception_chain(exc)).lower()


def _typed_provider_error(exc: BaseException) -> tuple[str, str] | None:
    """Classify by exception *type* first (timeout before transport: several
    httpx timeouts are also transport errors, and timeout is the more
    specific diagnosis). Returns None when no typed provider failure is
    present anywhere on the chain."""
    for current in _exception_chain(exc):
        if isinstance(current, (httpx.TimeoutException, TimeoutError)):
            return ("provider_timeout", _PROVIDER_MESSAGES["provider_timeout"])
        if isinstance(current, (httpx.TransportError, ConnectionError)):
            return (
                "provider_unavailable",
                _PROVIDER_MESSAGES["provider_unavailable"],
            )
    return None


def _message_provider_error(text: str) -> tuple[str, str] | None:
    """Message-text fallback for provider failures, most specific first.
    Bare status numbers (``429``/``503`` substrings) are deliberately not
    matched here: they produce false positives in unrelated messages
    (ports, counts, ids) and a real status is already handled earlier."""
    if any(marker in text for marker in _CAPACITY_MARKERS):
        return ("provider_capacity", _PROVIDER_MESSAGES["provider_capacity"])
    if "rate limit" in text or "rate_limited" in text or "too many requests" in text:
        return (
            "provider_rate_limited",
            _PROVIDER_MESSAGES["provider_rate_limited"],
        )
    if "timed out" in text or "timeout" in text:
        return ("provider_timeout", _PROVIDER_MESSAGES["provider_timeout"])
    if "unparseable" in text or "invalid response" in text or "empty response" in text:
        return (
            "provider_invalid_response",
            _PROVIDER_MESSAGES["provider_invalid_response"],
        )
    if "connection" in text or "connect" in text or "network" in text:
        return (
            "provider_unavailable",
            _PROVIDER_MESSAGES["provider_unavailable"],
        )
    return None


def _classify_provider_error(exc: Exception) -> tuple[str | None, str] | None:
    """Classify provider exceptions into structured error codes and messages.

    Typed exceptions win first, then the HTTP status on the cause chain
    (via ``provider_error_code``), then message matching as a fallback.
    Returns (error_code, error_message) tuple, or None if the exception
    doesn't match any classified category. Preserves the original exception
    and never exposes credentials or prompt details.
    """
    typed = _typed_provider_error(exc)
    if typed is not None:
        return typed
    code = provider_error_code(exc)
    if code is not None:
        return (code, _PROVIDER_MESSAGES.get(code, _PROVIDER_MESSAGES["provider_unavailable"]))
    return _message_provider_error(_chain_text(exc))


def _classify_generation_error(exc: BaseException) -> tuple[str, str]:
    """Map any generation failure to one explicit, user-safe error category.

    Precedence is deliberate and tested:
    1. SQLAlchemy failures are database failures even when their messages
       contain "connection"/"503" — never provider errors.
    2. Typed provider transport/timeout exceptions.
    3. Provider HTTP status (status beats message text).
    4. ValueError anywhere on the chain is artifact validation.
    5. Message fallbacks, most specific first: moderation, verification,
       then provider wording.
    6. Anything else is an unexpected internal error — never guessed.
    """
    if any(isinstance(current, SQLAlchemyError) for current in _exception_chain(exc)):
        return (
            "database_transaction_failed",
            "A database issue interrupted the generation. Please retry.",
        )
    typed = _typed_provider_error(exc)
    if typed is not None:
        return typed
    code = provider_error_code(exc)
    if code is not None:
        return (code, _PROVIDER_MESSAGES.get(code, _PROVIDER_MESSAGES["provider_unavailable"]))
    if any(isinstance(current, ValueError) for current in _exception_chain(exc)):
        return (
            "artifact_validation_failed",
            "The generated artifact failed validation and was not saved.",
        )
    text = _chain_text(exc)
    if "moderation" in text or "content_policy" in text:
        return (
            "moderation_rejected",
            "That request was flagged by content moderation and was not generated.",
        )
    if "verification" in text or "could not produce a verified artifact" in text:
        return (
            "verification_failed",
            "I could not produce a verified artifact from that request. Please make the learning goal or format more specific.",
        )
    provider_message = _message_provider_error(text)
    if provider_message is not None:
        return provider_message
    return (
        "unexpected_internal_error",
        "The Studio agent could not complete that request. Please try again.",
    )


def _validate_selected_game_artifact(
    artifact: dict | None, game_type: str | None
) -> None:
    """Re-check the selected playable contract before anything is persisted."""
    if not game_type:
        return
    from app.games.game_specs import validate_game_content_for_type
    from app.services.game_artifact_service import validate_game_artifact

    parsed = validate_game_artifact(artifact)
    if parsed.typed is None:
        raise ValueError("Selected game type requires a typed V2 artifact")
    validate_game_content_for_type(parsed.typed, game_type)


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
    version_id, version_number = _version_info(db, created.current_version_id)
    if created.current_version_id is None or version_id is None:
        # create_module commits the module before its initial version; if
        # that version is missing the project must not be linked to an
        # artifact that was never completely persisted.
        return _safe_error(
            db,
            project,
            "The generated artifact could not be saved completely and was not linked to this project. Please retry.",
            code="artifact_persistence_failed",
            plan=plan,
        )
    project.content_module_id = created.id
    db.commit()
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
    state: RequirementState | None = None,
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
    if state is None:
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
        result = _deterministic_initial(db, project, brief, correlation_id, plan)
        return _mark_generated(db, project, state, result)
    if module_type not in _SUPPORTED_MODULE_TYPES:
        return _safe_error(
            db,
            project,
            f"The requested format '{module_type}' is not supported in AI Studio yet.",
            code="unsupported_format",
            plan=plan,
        )

    game_type = select_game_type(state) if module_type == "game" else None
    outcome = orchestrator.build_module(
        prompt=generation_prompt,
        level=level,
        module_type=module_type,
        game_type=game_type,
        item_count=state.item_count,
        on_step=observability.step_recorder(
            db, user_id=project.owner_id, flow="studio", surface="studio"
        ),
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
        # Preserve the verifier's own diagnosis in server logs (issues are
        # structural messages, never payload content) so a verification
        # failure is diagnosable after the fact.
        logger.warning(
            "Studio generation failed verification",
            extra={
                "project_id": project.id,
                "verification_score": outcome.verification.score,
                "verification_issues": [
                    {**issue, "message": str(issue.get("message", ""))[:300]}
                    for issue in outcome.issues
                ],
            },
        )
        return _safe_error(
            db,
            project,
            "I could not produce a verified artifact from that request. "
            "Please make the learning goal or format more specific.",
            code="verification_failed",
            plan=plan,
        )

    if module_type == "game" and game_type:
        try:
            _validate_selected_game_artifact(outcome.payload.artifact, game_type)
        except ValueError as exc:
            logger.warning(
                "Studio game artifact failed contract validation",
                extra={
                    "project_id": project.id,
                    "game_type": game_type,
                    "error": str(exc)[:300],
                },
            )
            return _safe_error(
                db,
                project,
                "The generated game artifact failed validation and was not saved.",
                code="artifact_validation_failed",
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
    version_id, version_number = _version_info(db, created.current_version_id)
    if created.current_version_id is None or version_id is None:
        # Same false-success guard as the deterministic path: never link a
        # project to a module whose initial version was not persisted.
        return _safe_error(
            db,
            project,
            "The generated artifact could not be saved completely and was not linked to this project. Please retry.",
            code="artifact_persistence_failed",
            plan=plan,
        )
    project.content_module_id = created.id
    state.last_generated_fp = state.fingerprint()
    project.requirements_json = state.to_json()
    db.commit()
    summary = (
        f"Generated a {module_type} artifact for this project. "
        f"Version {version_number or version_id or 'initial'} is ready in the preview."
    )
    summary = _with_platform_notes(summary, state)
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


def _with_platform_notes(summary: str, state: RequirementState) -> str:
    """State platform limits honestly instead of silently not meeting them."""
    notes = platform_notes(state)
    if not notes:
        return summary
    return f"{summary}\n\n{notes}"


def _mark_generated(
    db: Session,
    project: StudioProject,
    state: RequirementState,
    result: StudioGenerationResult,
) -> StudioGenerationResult:
    """Record which requirement fingerprint this artifact was built from."""
    if result.kind in ("artifact", "revision"):
        state.last_generated_fp = state.fingerprint()
        project.requirements_json = state.to_json()
        db.commit()
    return result


def _requirements_digest(state: RequirementState) -> str:
    """Short, factual restatement of the requirements that are applied."""
    bits: list[str] = []
    if state.effective_type():
        bits.append(state.effective_type())
    if state.level_evidence:
        bits.append(f"level {state.level_evidence}")
    if state.language:
        bits.append(state.language)
    if state.topic:
        bits.append(state.topic)
    if state.item_count:
        bits.append(f"exactly {state.item_count} items")
    if state.target_words:
        bits.append("words: " + ", ".join(state.target_words))
    if state.mechanics:
        bits.append("mechanics: " + ", ".join(state.mechanics))
    return "; ".join(bits) or "your current request"


def _regenerate(
    db: Session,
    project: StudioProject,
    actor: User,
    text: str,
    correlation_id: str | None,
    state: RequirementState,
) -> StudioGenerationResult:
    """Rebuild the artifact as a new version when the requirements changed.

    The project keeps one module and its full version history: a type change
    (flashcard -> game) updates the working contract and appends a version
    instead of discarding earlier work.
    """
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
            "That request was flagged by content moderation and was not generated.",
            code="moderation_rejected",
        )

    module_type = state.effective_type() or module.module_type
    if module_type not in _SUPPORTED_MODULE_TYPES:
        return _safe_error(
            db,
            project,
            f"The requested format '{module_type}' is not supported in AI Studio yet.",
            code="unsupported_format",
        )

    level = state.effective_level()
    generation_prompt = state.generation_prompt()
    plan = {
        "title": (state.objective.splitlines()[0] if state.objective else text)[:80],
        "module_type": module_type,
        "level": level,
        "status": "ready",
    }
    game_type = select_game_type(state) if module_type == "game" else None
    outcome = orchestrator.build_module(
        prompt=generation_prompt,
        level=level,
        module_type=module_type,
        game_type=game_type,
        item_count=state.item_count,
        on_step=observability.step_recorder(
            db, user_id=project.owner_id, flow="studio", surface="studio"
        ),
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
        logger.warning(
            "Studio regeneration failed verification",
            extra={
                "project_id": project.id,
                "verification_score": outcome.verification.score,
                "verification_issues": [
                    {**issue, "message": str(issue.get("message", ""))[:300]}
                    for issue in outcome.issues
                ],
            },
        )
        return _safe_error(
            db,
            project,
            "I could not produce a verified artifact from that request. "
            "Please make the learning goal or format more specific.",
            code="verification_failed",
            plan=plan,
        )

    if module_type == "game" and game_type:
        try:
            _validate_selected_game_artifact(outcome.payload.artifact, game_type)
        except ValueError as exc:
            logger.warning(
                "Studio regenerated game artifact failed contract validation",
                extra={
                    "project_id": project.id,
                    "game_type": game_type,
                    "error": str(exc)[:300],
                },
            )
            return _safe_error(
                db,
                project,
                "The regenerated game artifact failed validation and was not saved.",
                code="artifact_validation_failed",
                plan=plan,
            )

    artifact = outcome.payload.artifact
    if not isinstance(artifact, dict):
        return _safe_error(
            db,
            project,
            "The regenerated artifact was empty and was not saved.",
            code="invalid_artifact",
            plan=plan,
        )
    try:
        publication_snapshot.validate_artifact_for_module(module_type, artifact)
    except ValueError:
        return _safe_error(
            db,
            project,
            "The regenerated artifact failed validation and was not saved.",
            code="invalid_artifact",
            plan=plan,
        )

    source_prompt = (
        f"[studio:{correlation_id}] {generation_prompt}"
        if correlation_id
        else generation_prompt
    )
    # The working module follows the new contract; every earlier version stays.
    module.module_type = module_type
    module.level = level
    module.title = outcome.payload.title or module.title
    module.body = outcome.payload.text_response
    module.summary = outcome.payload.description
    module.source_prompt = source_prompt
    module.confidence = outcome.confidence
    module.verification = json.dumps(
        {
            "status": outcome.status,
            "score": outcome.verification.score,
            "issues": outcome.issues,
            "plan": outcome.plan.model_dump(),
        }
    )
    db.query(ModuleQuestion).filter(
        ModuleQuestion.module_id == module.id
    ).delete(synchronize_session=False)
    for idx, q in enumerate(outcome.payload.questions):
        db.add(
            ModuleQuestion(
                module_id=module.id,
                position=idx,
                question=q.question,
                options=json.dumps(q.options),
                answer=q.answer,
                explanation=q.explanation,
                skill=q.skill,
            )
        )

    version = version_service.create_version(
        db,
        module.id,
        json.dumps(artifact),
        description=(
            f"studio:{correlation_id}: regenerated as {module_type}"
            if correlation_id
            else f"Regenerated as {module_type}"
        ),
        created_by=actor.id,
    )
    db.refresh(module)
    summary = (
        f"Regenerated the artifact as a {module_type}. Version "
        f"{version.version_number} is ready in the preview; earlier versions "
        "remain available."
    )
    summary = _with_platform_notes(summary, state)
    message_id = _save_assistant(db, project, summary, "studio_artifact")
    result = StudioGenerationResult(
        kind="revision",
        text=summary,
        message_id=message_id,
        module_id=module.id,
        version_id=version.id,
        version_number=version.version_number,
        artifact_kind=module_type,
        plan=plan,
    )
    return _mark_generated(db, project, state, result)


def _confirm(
    db: Session,
    project: StudioProject,
    state: RequirementState,
    module: ContentModule,
) -> StudioGenerationResult:
    """Requirements are already applied: confirm, never re-ask or re-generate."""
    version_id, version_number = _version_info(db, module.current_version_id)
    summary = (
        f"Your requirements are already applied to this {module.module_type} "
        f"artifact ({_requirements_digest(state)}). Version "
        f"{version_number or version_id or 'current'} is current in the preview "
        "- tell me what to change and I will revise it."
    )
    summary = _with_platform_notes(summary, state)
    message_id = _save_assistant(db, project, summary, "studio_artifact")
    return StudioGenerationResult(
        kind="unchanged",
        text=summary,
        message_id=message_id,
        module_id=module.id,
        artifact_kind=module.module_type,
        plan={
            "title": (state.objective.splitlines()[0] if state.objective else "")[:80],
            "module_type": state.effective_type() or module.module_type,
            "level": state.effective_level(),
            "status": "ready",
        },
    )


def _revision(
    db: Session,
    project: StudioProject,
    actor: User,
    text: str,
    correlation_id: str | None = None,
    state: RequirementState | None = None,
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

    # Persist the requirement-state fingerprint after a successful revision
    # so the next message is judged against what is actually applied.
    if state is not None:
        state.last_generated_fp = state.fingerprint()
        project.requirements_json = state.to_json()
        db.commit()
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
        # Every message updates the persisted requirement state first, so a
        # later message can never lose what the user already said and the same
        # information is never asked for twice.
        state = RequirementState.from_json(project.requirements_json).merge(text)
        project.requirements_json = state.to_json()
        db.commit()

        if project.content_module_id is None:
            return _initial_generation(
                db, project, actor, text, correlation_id, state
            )

        module = db.get(ContentModule, project.content_module_id)
        module_type = module.module_type if module is not None else None
        action = decide_action(state, module_type=module_type, text=text)
        if action == "generate":
            # Requirements changed since the artifact was built (new type,
            # level, topic, count or pinned words): rebuild it as a new version.
            return _regenerate(db, project, actor, text, correlation_id, state)
        if action == "confirm" and module is not None:
            # A repeated complete prompt: confirm what is already applied
            # instead of clarifying again or generating a duplicate version.
            return _confirm(db, project, state, module)
        return _revision(db, project, actor, text, correlation_id, state)
    except Exception as exc:
        # Never let a desynchronized connection's rollback failure mask the
        # original error: invalidate it so the pool cannot reuse it.
        safe_rollback(db)
        logger.exception(
            "Studio generation failed",
            extra={"project_id": project.id},
        )
        # Structured error classification: typed exceptions and HTTP status
        # outrank message matching, and database failures can never be
        # mistaken for provider failures. The full traceback stays in the
        # server log above; only the safe category message reaches the user.
        error_code, error_message = _classify_generation_error(exc)
        return _safe_error(
            db,
            project,
            error_message,
            code=error_code,
        )
