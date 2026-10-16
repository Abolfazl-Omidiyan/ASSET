"""Agent output normalization + server-side grading.

Moved out of the old ``main.py`` so it can be unit-tested in isolation.
"""

from __future__ import annotations

import re
from typing import Any

from app.schemas.agent import AgentPayload, Question


def normalize_agent_payload(raw_data: Any) -> AgentPayload:
    """Coerce loosely-structured LLM JSON into a strict :class:`AgentPayload`.

    Tolerates the many shapes models return (reply/message/description,
    quiz/items, choices/answers, correct_answer/correct/...).
    """
    if not isinstance(raw_data, dict):
        return AgentPayload(text_response=str(raw_data), questions=[])

    text_reply = (
        raw_data.get("text_response")
        or raw_data.get("reply")
        or raw_data.get("message")
        or raw_data.get("description")
        or "Here is your customized learning session:"
    )

    raw_questions = raw_data.get("questions") or raw_data.get("quiz") or raw_data.get("items") or []
    if not isinstance(raw_questions, list):
        raw_questions = []

    questions: list[Question] = []
    for idx, q in enumerate(raw_questions):
        if not isinstance(q, dict):
            continue

        q_text = (
            q.get("question")
            or q.get("question_text")
            or q.get("title")
            or q.get("text")
            or f"Question {idx + 1}"
        )

        opts = q.get("options") or q.get("choices") or q.get("answers") or []
        if isinstance(opts, dict):
            opts = list(opts.values())
        options = [str(o).strip() for o in opts if o is not None and str(o).strip()]

        correct = (
            q.get("answer")
            or q.get("correct_answer")
            or q.get("correctAnswer")
            or q.get("correct")
            or q.get("solution")
            or q.get("correct_option")
            or ""
        )
        explanation = (
            q.get("explanation")
            or q.get("reason")
            or q.get("feedback")
            or q.get("detail")
            or "Review the question context above."
        )

        questions.append(
            Question(
                id=q.get("id") or (idx + 1),
                question=str(q_text).strip(),
                options=options,
                answer=str(correct).strip(),
                explanation=str(explanation).strip(),
            )
        )

    return AgentPayload(
        title=str(raw_data.get("title") or "Interactive Practice"),
        description=str(raw_data.get("description") or ""),
        text_response=str(text_reply).strip(),
        questions=questions,
    )


def resolve_correct_answer(question: Question | dict[str, Any]) -> str:
    if isinstance(question, dict):
        candidate = (
            question.get("answer")
            or question.get("correct_answer")
            or question.get("correct")
            or (question.get("options") or [""])[0]
        )
    else:
        candidate = question.answer or (question.options[0] if question.options else "")
    return str(candidate).strip()


def answers_match(selected: str, target: str) -> bool:
    """Lenient comparison so "A) foo" == "foo" == "A"."""
    if not selected or not target:
        return False
    sel, ans = selected.strip().lower(), target.strip().lower()
    if sel == ans:
        return True

    strip_prefix = lambda s: re.sub(r"^[a-d0-9][\).\:\-\s]+", "", s).strip()  # noqa: E731
    if strip_prefix(sel) == strip_prefix(ans):
        return True

    def letter(s: str) -> str | None:
        m = re.match(r"^([a-d])[\).\:\-\s]", s)
        return m.group(1) if m else None

    sel_l = letter(sel)
    ans_l = ans if len(ans) == 1 else letter(ans)
    if sel_l and ans_l and sel_l == ans_l:
        return True

    return sel in ans or ans in sel
