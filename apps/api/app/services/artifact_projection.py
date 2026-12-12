"""Learner-safe projections of structured content artifacts.

Answer keys live in the persisted artifact JSON so that grading can stay
server-side. Every response that is not explicitly teacher-owned (or admin)
must pass through this module before serialization. The functions are pure:
they deep-copy their input and never mutate the stored artifact.

Field policy is exact-name based and recursive. Only recognized answer-bearing
names are removed; prompts, options, hints, instructions and other teaching
fields are preserved. This cannot detect an answer written into arbitrary prose
or embedded in an option's text.
"""

from __future__ import annotations

import copy
from typing import Any

# Fields that carry the answer key or its rationale for quiz/exam questions.
# Exact names only: ``keyword`` or ``monkey`` must never be treated as ``key``.
_QUESTION_PRIVATE_FIELDS = frozenset(
    {
        "answer",
        "answer_key",
        "answerKey",
        "correct_answer",
        "correctAnswer",
        "correct_answers",
        "correctAnswers",
        "correct",
        "correct_option",
        "correctOption",
        "key",
        "solution",
        "explanation",
        "rationale",
        "scoring",
        "expected",
        "expected_answer",
        "expectedAnswer",
        "accepted_answers",
        "acceptedAnswers",
        "acceptable_answers",
        "acceptableAnswers",
        "alternatives",
        "alt_answers",
    }
)

# Game rounds carry the expected response in ``answer`` plus optional accepted
# alternatives. Every alias is answer material and must stay server-side.
_GAME_PRIVATE_FIELDS = frozenset(
    {
        "answer",
        "correct_answer",
        "correctAnswer",
        "correct",
        "solution",
        "expected",
        "expected_answer",
        "expectedAnswer",
        "accepted_answers",
        "acceptedAnswers",
        "acceptable_answers",
        "acceptableAnswers",
        "alternatives",
        "alt_answers",
        "answer_key",
        "answerKey",
        "rubric",
        "evaluation",
        "evaluation_config",
        "correct_option_ids",
        "correct_order",
        "correct_matches",
    }
)

_ASSESSMENT_TYPES = frozenset({"quiz", "exam"})


def _strip_private(value: Any, fields: frozenset[str]) -> Any:
    """Deep-copy ``value`` while removing ``fields`` at every nesting level."""
    if isinstance(value, dict):
        return {
            key: _strip_private(item, fields)
            for key, item in value.items()
            if key not in fields
        }
    if isinstance(value, list):
        return [_strip_private(item, fields) for item in value]
    return copy.deepcopy(value)


def learner_safe_artifact(
    artifact: Any, module_type: str | None = None
) -> dict[str, Any] | None:
    """Return a learner/public-safe copy of an artifact.

    Protection is enabled when either the module type or the artifact type is
    an assessment/game. That union is deliberate: a mismatched or malformed
    ``artifact.type`` must never turn answer stripping off.
    """
    if not isinstance(artifact, dict):
        return None

    safe = copy.deepcopy(artifact)
    artifact_type = str(safe.get("type") or "").strip().lower()
    module_kind = str(module_type or "").strip().lower()

    is_assessment = (
        artifact_type in _ASSESSMENT_TYPES or module_kind in _ASSESSMENT_TYPES
    )
    is_game = artifact_type == "game" or module_kind == "game"

    if is_assessment:
        safe = _strip_private(safe, _QUESTION_PRIVATE_FIELDS)
    if is_game:
        safe = _strip_private(safe, _GAME_PRIVATE_FIELDS)

    return safe
