"""Build, validate and load immutable publication snapshots (Phase 1D)."""

from __future__ import annotations

import json
from typing import Any

from app.models.content import ContentModule
from app.models.content_version import ContentModuleVersion
from app.schemas.publication import PublishedModuleSnapshot, PublishedQuestion


class InvalidPublication(ValueError):
    """Stored publication data is structurally invalid."""


_STRUCTURED_TYPES = {
    "mini_app": "mini_app",
    "flashcard": "flashcard",
    "game": "game",
    "quiz": "quiz",
    "exam": "exam",
}


def _artifact_questions(artifact: dict[str, Any]) -> list[dict[str, Any]]:
    artifact_type = artifact.get("type")
    questions: list[Any] = []
    if artifact_type == "quiz":
        questions = list(artifact.get("questions") or [])
    elif artifact_type == "exam":
        for section in artifact.get("sections") or []:
            if isinstance(section, dict):
                questions.extend(section.get("questions") or [])
    return [question for question in questions if isinstance(question, dict)]


def load_version_artifact(version: ContentModuleVersion) -> dict[str, Any] | None:
    """Parse the version artifact, raising when stored JSON is invalid.

    ``None`` is a valid artifact for non-structured contents (reading,
    listening, lesson, video). Callers that serve learners may translate the
    raised ``ValueError`` into a safe unavailable response.
    """
    if not version.artifact_json:
        return None
    try:
        artifact = json.loads(version.artifact_json)
    except (TypeError, ValueError) as exc:
        raise InvalidPublication("Published artifact is invalid") from exc
    if not isinstance(artifact, dict):
        raise InvalidPublication("Published artifact is invalid")
    return artifact


def validate_artifact_for_module(
    module_type: str, artifact: dict[str, Any] | None
) -> None:
    """Reject publication of an artifact that cannot serve its module type."""
    expected = _STRUCTURED_TYPES.get(module_type)
    if expected is not None:
        if not isinstance(artifact, dict):
            raise ValueError(f"A {module_type} module needs a {expected} artifact")
        actual = str(artifact.get("type") or "").strip().lower()
        if actual != expected:
            raise ValueError(
                f"Artifact type {actual or '(missing)'} does not match module type {module_type}"
            )

    if module_type in ("quiz", "exam") and not _artifact_questions(artifact or {}):
        raise ValueError("Assessment artifact has no questions")

    if module_type == "game" or (
        isinstance(artifact, dict) and artifact.get("type") == "game"
    ):
        from app.services.game_artifact_service import validate_game_artifact

        validate_game_artifact(artifact)


def _question_options(question) -> list[str]:
    if not question.options:
        return []
    try:
        options = json.loads(question.options)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Question {question.id} has invalid options") from exc
    if not isinstance(options, list):
        raise InvalidPublication(f"Question {question.id} has invalid options")
    return [str(option) for option in options]


def build_snapshot(module: ContentModule) -> PublishedModuleSnapshot:
    """Deterministically snapshot learner-visible module state."""
    questions = [
        PublishedQuestion(
            id=question.id,
            position=question.position,
            question=question.question,
            options=_question_options(question),
            answer=question.answer,
            explanation=question.explanation,
            skill=question.skill,
        )
        for question in sorted(module.questions, key=lambda row: (row.position, row.id))
    ]
    return PublishedModuleSnapshot(
        module_id=module.id,
        title=module.title,
        module_type=module.module_type,
        level=module.level,
        topic=module.topic,
        body=module.body,
        summary=module.summary,
        confidence=module.confidence,
        created_by=module.created_by,
        created_at=module.created_at,
        questions=questions,
    )


def snapshot_json(snapshot: PublishedModuleSnapshot) -> str:
    """Stable JSON so equal snapshots serialize identically."""
    return json.dumps(
        snapshot.model_dump(mode="json"),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def require_snapshot(version: ContentModuleVersion) -> PublishedModuleSnapshot:
    """Load an existing snapshot, raising if it is missing or foreign."""
    if not version.snapshot_json:
        raise ValueError("Publication snapshot is missing")
    try:
        snapshot = PublishedModuleSnapshot.model_validate_json(version.snapshot_json)
    except ValueError as exc:
        raise ValueError("Publication snapshot is invalid") from exc
    if snapshot.module_id != version.module_id:
        raise ValueError("Publication snapshot does not belong to this version")
    return snapshot


def load_snapshot(version: ContentModuleVersion) -> PublishedModuleSnapshot | None:
    """Lenient reader for learner paths: invalid snapshots are unavailable."""
    try:
        return require_snapshot(version)
    except ValueError:
        return None
