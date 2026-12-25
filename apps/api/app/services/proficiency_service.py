"""Proficiency test — level finder for learners who don't know their level.

Generates a short test (5 questions per CEFR band) and recommends a starting
level based on the score. Uses the existing LLM infrastructure.
"""

from __future__ import annotations

import json
from typing import Any

from app.agents.llm import complete_json
from app.schemas.agent import AgentPayload, Question

_LEVELS = ["Beginner", "Intermediate", "Advanced"]

_SYSTEM = (
    "You are ASSET's Proficiency Tester. Generate a short English proficiency test. "
    "Return ONLY strict JSON with keys: questions (array). "
    "Each question needs: id (int), level (Beginner/Intermediate/Advanced), "
    "question (string), options (4 choices), answer (exact text of one option), "
    "explanation (string). "
    "Generate 5 questions per level (15 total). Questions should test grammar, "
    "vocabulary, and reading comprehension at each level. "
    "Beginner: A1-A2 simple sentences. Intermediate: B1-B2 compound sentences. "
    "Advanced: C1-C2 complex syntax and nuanced vocabulary."
)


def generate_test() -> list[dict[str, Any]]:
    """Generate 15 proficiency test questions (5 per level)."""
    result = complete_json(_SYSTEM, "Generate the proficiency test now.", surface="studio", temperature=0.7, max_tokens=4000)
    if result.data.get("_parse_error"):
        return []
    raw = result.data.get("questions", [])
    if not isinstance(raw, list):
        return []
    questions = []
    for idx, q in enumerate(raw):
        if not isinstance(q, dict):
            continue
        level = str(q.get("level", "Beginner")).strip()
        if level not in _LEVELS:
            level = "Beginner"
        opts = q.get("options") or []
        if isinstance(opts, dict):
            opts = list(opts.values())
        options = [str(o).strip() for o in opts if o is not None and str(o).strip()]
        if len(options) < 2:
            continue
        answer = str(q.get("answer") or "").strip()
        if not answer or answer not in options:
            answer = options[0]
        questions.append({
            "id": q.get("id") or (idx + 1),
            "level": level,
            "question": str(q.get("question") or f"Question {idx + 1}").strip(),
            "options": options,
            "answer": answer,
            "explanation": str(q.get("explanation") or "").strip(),
        })
    return questions


def score_test(answers: list[dict[str, Any]]) -> str:
    """Score the test and return the recommended level.

    answers: list of {level, correct: bool}
    """
    by_level: dict[str, list[bool]] = {"Beginner": [], "Intermediate": [], "Advanced": []}
    for a in answers:
        lvl = a.get("level", "Beginner")
        if lvl in by_level:
            by_level[lvl].append(bool(a.get("correct", False)))

    def pass_rate(level: str) -> float:
        results = by_level.get(level, [])
        if not results:
            return 0.0
        return sum(results) / len(results)

    if pass_rate("Advanced") >= 0.6:
        return "Advanced"
    if pass_rate("Intermediate") >= 0.6:
        return "Intermediate"
    return "Beginner"
