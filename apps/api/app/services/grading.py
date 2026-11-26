"""Agent output normalization + server-side grading.

Moved out of the old ``main.py`` so it can be unit-tested in isolation.
"""

from __future__ import annotations

import random
import re
from typing import Any

from app.schemas.agent import AgentPayload, Question

_OPTION_PREFIX = re.compile(r"^[a-d0-9][\).\:\-\s]+")
_LETTER_ONLY = re.compile(r"^[a-d]$")
# Sentence-final punctuation, stripped from the last word of a word-order answer.
_TRAILING_PUNCT = re.compile(r"(?<=[\w'\u2019])[.,!?;:]+$")

# Activity kinds the agent may request. Anything else falls back to a plain MCQ.
_WORD_ORDER_ALIASES = {"word_order", "word order", "sentence_builder", "word_order_game"}


def _shuffled_tokens(answer: str) -> list[str]:
    """Split a sentence into words and shuffle them (never returns the solved order).

    Trailing sentence punctuation is detached from the last word so that word can
    move: otherwise a learner who correctly fronts a time phrase produces
    "yesterday. She finished the report" and the puzzle is unfairly unsolvable.
    """
    tokens = answer.split()
    if tokens:
        stripped = _TRAILING_PUNCT.sub("", tokens[-1])
        if stripped:
            tokens[-1] = stripped
    if len(tokens) < 2:
        return tokens
    shuffled = tokens[:]
    for _ in range(8):
        random.shuffle(shuffled)
        if shuffled != tokens:
            break
    return shuffled


def _strip_option_prefix(value: str) -> str:
    return _OPTION_PREFIX.sub("", value).strip()


def _leading_letter(value: str) -> str | None:
    if _LETTER_ONLY.match(value):
        return value
    match = re.match(r"^([a-d])[\).\:\-\s]", value)
    return match.group(1) if match else None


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

    kind = str(raw_data.get("kind") or raw_data.get("activity") or "mcq").strip().lower()
    kind = "word_order" if kind in _WORD_ORDER_ALIASES else "mcq"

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

        question = Question(
            id=q.get("id") or (idx + 1),
            question=str(q_text).strip(),
            options=options,
            answer=str(correct).strip(),
            explanation=str(explanation).strip(),
            skill=str(q.get("skill") or q.get("topic") or "").strip() or None,
        )
        if kind == "word_order":
            # The answer is the ordered sentence; derive shuffled word tokens from
            # it so the puzzle is always solvable and the key stays server-side.
            question.options = _shuffled_tokens(question.answer)
        questions.append(question)

    return AgentPayload(
        title=str(raw_data.get("title") or "Interactive Practice"),
        description=str(raw_data.get("description") or ""),
        text_response=str(text_reply).strip(),
        kind=kind,
        questions=questions,
        artifact=raw_data.get("artifact") if isinstance(raw_data.get("artifact"), dict) else None,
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


_SENTENCE_TOKEN = re.compile(r"[a-z0-9']+")


def sentence_tokens(value: str) -> list[str]:
    """Lowercased word tokens, ignoring case, whitespace and punctuation.

    Punctuation is deliberately dropped so that ``"growth."`` and ``"growth"``
    compare equal — the trailing period belongs to whichever word ends the
    sentence and must not decide correctness.
    """
    return _SENTENCE_TOKEN.findall((value or "").lower())


def is_word_order_attempt(selected: str, target: str) -> bool:
    """True when ``selected`` rebuilds ``target`` from the same words, reordered.

    This is the signal that a wrong-looking answer may in fact be a valid
    alternative sentence order rather than a genuine mistake: the learner used
    exactly the words they were given, so the only question is grammaticality.
    """
    sel, ans = sentence_tokens(selected), sentence_tokens(target)
    return len(ans) > 1 and len(sel) == len(ans) and sorted(sel) == sorted(ans)


def same_word_order(selected: str, target: str) -> bool:
    """True when the words appear in the same order, ignoring case and punctuation.

    A "free" exact match: it needs no model call, and it means a learner who
    reproduces the key but whose assembled sentence lacks the final full stop (or
    places it differently) is still graded correct.
    """
    sel, ans = sentence_tokens(selected), sentence_tokens(target)
    return bool(ans) and sel == ans


def answers_match(selected: str, target: str) -> bool:
    """Compare a selected option with the correct answer.

    Handles the common formats models emit ("A) foo", "B", "foo"). Deliberately
    *strict*: no substring matching, so "finished" never grades as correct for
    "had finished".
    """
    if not selected or not target:
        return False
    sel, ans = selected.strip().lower(), target.strip().lower()
    if sel == ans:
        return True

    sel_stripped = _strip_option_prefix(sel)
    ans_stripped = _strip_option_prefix(ans)
    if sel_stripped and ans_stripped and sel_stripped == ans_stripped:
        return True

    sel_letter = _leading_letter(sel)
    ans_letter = _leading_letter(ans)
    if sel_letter and ans_letter and sel_letter == ans_letter:
        return True

    return False
