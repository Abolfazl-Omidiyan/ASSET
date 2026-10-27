"""Planner agent.

Turns a teacher's natural-language prompt into an explicit, reviewable plan:
learning objectives, target skills and the shape of the activity. The plan is
handed to the Generator so generation is grounded rather than free-form.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.agents.llm import complete_json

CEFR_GUIDE = {
    "Beginner": "CEFR A1-A2: simple everyday vocabulary, short sentences, friendly explanations.",
    "Intermediate": "CEFR B1-B2: business idioms, professional context, compound sentences.",
    "Advanced": "CEFR C1-C2: nuanced diplomatic language, complex syntax, native-level expressions.",
}

# Questions each module type should contain (also used by the Verifier).
# mini_app: 0 MCQ questions — the module IS the interactive app (graph + task).
QUESTION_COUNT = {"quiz": 6, "game": 5, "lesson": 3, "reading": 4, "flashcard": 10, "mini_app": 0}


class ModulePlan(BaseModel):
    title: str
    objectives: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    vocabulary: list[str] = Field(default_factory=list)
    question_count: int = 3
    difficulty_notes: str = ""


_SYSTEM = (
    "You are ASSET's Curriculum Planner agent.\n"
    "You design the *pedagogical plan* for a single learning module. "
    "You never write the module itself — only the plan.\n"
    "Return ONLY strict JSON with keys: title, objectives (2-4 strings), "
    "skills (2-4 short mastery labels, e.g. 'Past Perfect'), vocabulary "
    "(3-8 strings), question_count (int), difficulty_notes (string)."
)


def _fallback(prompt: str, level: str, module_type: str) -> ModulePlan:
    return ModulePlan(
        title=prompt.strip()[:60] or f"{module_type.title()} practice",
        objectives=[f"Practise {module_type} content at {level} level"],
        skills=[module_type.title()],
        vocabulary=[],
        question_count=QUESTION_COUNT.get(module_type, 3),
        difficulty_notes=CEFR_GUIDE.get(level, CEFR_GUIDE["Intermediate"]),
    )


def _coerce_str_list(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    return []


def plan(*, prompt: str, level: str, module_type: str) -> tuple[ModulePlan, int, int]:
    """Produce a module plan. Returns ``(plan, prompt_tokens, completion_tokens)``."""
    user_prompt = (
        f"Module type: {module_type}\n"
        f"Target level: {level} ({CEFR_GUIDE.get(level, 'CEFR B1')})\n"
        f"Aim for {QUESTION_COUNT.get(module_type, 3)} questions.\n"
        f"Teacher request: {prompt}"
    )

    try:
        result = complete_json(_SYSTEM, user_prompt, temperature=0.4, max_tokens=700)
    except Exception:
        return _fallback(prompt, level, module_type), 0, 0

    data = result.data
    if data.get("_parse_error"):
        return _fallback(prompt, level, module_type), result.prompt_tokens, result.completion_tokens

    try:
        count = int(data.get("question_count") or QUESTION_COUNT.get(module_type, 3))
    except (TypeError, ValueError):
        count = QUESTION_COUNT.get(module_type, 3)

    skills = _coerce_str_list(data.get("skills")) or [module_type.title()]
    module_plan = ModulePlan(
        title=str(data.get("title") or _fallback(prompt, level, module_type).title).strip(),
        objectives=_coerce_str_list(data.get("objectives")),
        skills=skills[:4],
        vocabulary=_coerce_str_list(data.get("vocabulary"))[:8],
        question_count=max(1, min(count, 20)),
        difficulty_notes=str(data.get("difficulty_notes") or "").strip()
        or CEFR_GUIDE.get(level, CEFR_GUIDE["Intermediate"]),
    )
    return module_plan, result.prompt_tokens, result.completion_tokens


def expected_question_count(module_type: str) -> int:
    return QUESTION_COUNT.get(module_type, 3)


def cefr_hint(level: str) -> str:
    return CEFR_GUIDE.get(level, CEFR_GUIDE["Intermediate"])
