"""Verifier agent.

Checks a generated payload for structural correctness and repairs what it can
(answer text that is really an option letter, answers not present in options,
missing explanations, wrong question count). Deterministic and free — the
optional LLM review lives behind ``ENABLE_LLM_VERIFIER``.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.agents.llm import complete_json
from app.agents.planner import expected_question_count
from app.core.config import settings
from app.schemas.agent import AgentPayload, Question
from app.services.grading import answers_match

PASS_THRESHOLD = 0.7
MIN_OPTIONS = 2


class VerificationIssue(BaseModel):
    severity: str  # "error" | "warning"
    message: str
    question_index: int | None = None


class VerificationResult(BaseModel):
    score: float
    passed: bool
    issues: list[VerificationIssue] = Field(default_factory=list)
    repaired: bool = False
    payload: AgentPayload
    prompt_tokens: int = 0
    completion_tokens: int = 0


def _repair_question(question: Question, *, is_flashcard: bool = False) -> tuple[Question, list[VerificationIssue]]:
    issues: list[VerificationIssue] = []

    # Deduplicate options while preserving order.
    seen: set[str] = set()
    unique_options: list[str] = []
    for opt in question.options:
        key = opt.strip().lower()
        if key and key not in seen:
            seen.add(key)
            unique_options.append(opt.strip())
    if len(unique_options) != len(question.options):
        issues.append(
            VerificationIssue(severity="warning", message="Removed duplicate/empty options")
        )
    question.options = unique_options

    # If the answer is an option letter ("B") or prefixed ("B) foo"), resolve it.
    # (Only relevant for MCQ-style questions; flashcards have no options.)
    if not is_flashcard and question.answer and question.options:
        if not any(answers_match(question.answer, opt) for opt in question.options):
            letter = question.answer.strip().lower()[:1]
            if letter in "abcd":
                index = ord(letter) - ord("a")
                if 0 <= index < len(question.options):
                    question.answer = question.options[index]
                    issues.append(
                        VerificationIssue(
                            severity="warning",
                            message="Resolved letter answer to option text",
                        )
                    )

    if not is_flashcard:
        if not question.options or len(question.options) < MIN_OPTIONS:
            issues.append(
                VerificationIssue(
                    severity="error", message="Question needs at least 2 options"
                )
            )
        elif not question.answer or not any(
            answers_match(question.answer, opt) for opt in question.options
        ):
            issues.append(
                VerificationIssue(
                    severity="error",
                    message="Correct answer does not match any option",
                    question_index=None,
                )
            )

    if not question.explanation:
        issues.append(
            VerificationIssue(severity="warning", message="Missing explanation")
        )
    if not question.skill:
        question.skill = question.skill or None

    # Flashcard-specific: front (question) and back (answer) must both be present.
    if is_flashcard:
        if not question.question.strip():
            issues.append(
                VerificationIssue(severity="error", message="Flashcard front (question) is empty")
            )
        if not question.answer.strip():
            issues.append(
                VerificationIssue(severity="error", message="Flashcard back (answer) is empty")
            )

    return question, issues


def _llm_review(payload: AgentPayload) -> list[VerificationIssue]:
    """Optional semantic review (off by default to control cost)."""
    system = (
        "You are ASSET's Verifier agent. Review the quiz for factual/linguistic "
        'errors. Return ONLY strict JSON: {"issues": [{"severity": "warning", '
        '"message": "..."}]}. Return an empty list if it is correct.'
    )
    import json

    user = json.dumps(payload.model_dump(), ensure_ascii=False)[:6000]
    try:
        result = complete_json(system, user, surface="studio", temperature=0.0, max_tokens=600, retries=0)
    except Exception:
        return []
    raw_issues = result.data.get("issues")
    if not isinstance(raw_issues, list):
        return []
    return [
        VerificationIssue(
            severity=str(item.get("severity") or "warning"),
            message=str(item.get("message") or "").strip(),
        )
        for item in raw_issues
        if isinstance(item, dict) and str(item.get("message") or "").strip()
    ]


def verify(
    *,
    payload: AgentPayload,
    level: str,
    module_type: str,
    game_type: str | None = None,
) -> VerificationResult:
    issues: list[VerificationIssue] = []
    repaired = False
    is_flashcard = module_type == "flashcard"
    is_mini_app = module_type == "mini_app"

    if not payload.text_response.strip():
        issues.append(VerificationIssue(severity="warning", message="Empty body text"))

    expected = expected_question_count(module_type)
    # A selected V2 game carries its question surface in artifact rounds, not
    # the legacy ModuleQuestion side channel.
    if not (module_type == "game" and game_type) and len(payload.questions) != expected:
        issues.append(
            VerificationIssue(
                severity="warning",
                message=f"Expected {expected} questions, got {len(payload.questions)}",
            )
        )

    for idx, question in enumerate(payload.questions):
        fixed, q_issues = _repair_question(question, is_flashcard=is_flashcard)
        for issue in q_issues:
            if issue.question_index is None:
                issue = issue.model_copy(update={"question_index": idx})
            issues.append(issue)
            if issue.severity == "warning":
                repaired = True
        payload.questions[idx] = fixed

    # Artifact structural check: type must match module_type.
    _TYPE_MAP = {"mini_app": "mini_app", "flashcard": "flashcard", "game": "game", "quiz": "quiz", "exam": "exam"}
    expected_artifact_type = _TYPE_MAP.get(module_type)
    if expected_artifact_type is not None:
        art = payload.artifact
        if not isinstance(art, dict) or art.get("type") != expected_artifact_type:
            issues.append(VerificationIssue(severity="error", message=f"Missing or invalid artifact of type {expected_artifact_type}"))
        elif module_type == "game":
            from app.games.game_specs import validate_game_content_for_type
            from app.services.game_artifact_service import validate_game_artifact

            try:
                parsed = validate_game_artifact(art)
                if game_type:
                    if parsed.typed is None:
                        raise ValueError(
                            "Selected game type requires a V2 typed artifact"
                        )
                    validate_game_content_for_type(parsed.typed, game_type)
            except ValueError as exc:
                issues.append(
                    VerificationIssue(
                        severity="error",
                        message=f"Invalid game artifact: {exc}",
                    )
                )

    # Mini-app-specific: the body must contain the required sections.
    if is_mini_app:
        body = payload.text_response
        for heading in ("## Task", "## Visual", "## Vocabulary", "## Model Answer", "## Feedback Criteria"):
            if heading not in body:
                issues.append(
                    VerificationIssue(severity="warning", message=f"Missing section: {heading}")
                )

    if settings.enable_llm_verifier:
        issues.extend(_llm_review(payload))

    errors = sum(1 for i in issues if i.severity == "error")
    warnings = sum(1 for i in issues if i.severity == "warning")

    # Score: start at 1.0, penalize errors hard and warnings lightly.
    score = max(0.0, 1.0 - (0.35 * errors) - (0.06 * warnings))
    if not payload.questions and not (module_type == "game" and game_type):
        score = min(score, 0.4)
    score = round(min(0.99, score), 2)

    return VerificationResult(
        score=score,
        passed=errors == 0 and score >= PASS_THRESHOLD,
        issues=issues,
        repaired=repaired,
        payload=payload,
    )
