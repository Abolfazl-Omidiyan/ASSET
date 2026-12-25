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
        result = complete_json(_SYSTEM, user_prompt, surface="studio", temperature=0.4, max_tokens=700)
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


def _deterministic_brief(prompt: str, module_type: str | None, level: str | None) -> "GenerationBrief":
    from app.schemas.requirements import GenerationBrief, ClarificationQuestion
    mt = module_type or "quiz"
    lvl = level or "Intermediate"
    questions = []
    if level is None:
        questions.append(ClarificationQuestion(id="level", question="What proficiency level?", optional=False))
    if module_type is None:
        questions.append(ClarificationQuestion(id="format", question="What content format?", optional=False))
    status = "ready" if not questions else "needs_clarification"
    return GenerationBrief(
        title=prompt.strip()[:60] or "Learning module",
        original_request=prompt,
        audience="learners",
        proficiency_level=lvl,
        learning_objectives=[],
        module_type=mt,
        activities=[],
        assessment="",
        feedback="",
        assumptions=["Deterministic fallback used."],
        open_questions=[q.question for q in questions],
        clarification_questions=questions,
        status=status,
        analysis_method="deterministic",
    )


def analyze_requirements(prompt: str, module_type: str | None = None, proficiency_level: str | None = None, previous_brief=None, answers=None) -> "GenerationBrief":
    from app.schemas.requirements import GenerationBrief, ClarificationQuestion
    # explicit overrides
    if previous_brief is not None:
        # apply answers
        brief = previous_brief.model_copy()
        if answers:
            for k, v in answers.items():
                if k == "level":
                    brief.proficiency_level = v
                elif k == "format":
                    brief.module_type = v
        # recompute questions
        qs = []
        if not brief.proficiency_level:
            qs.append(ClarificationQuestion(id="level", question="What proficiency level?", optional=False))
        if not brief.module_type:
            qs.append(ClarificationQuestion(id="format", question="What content format?", optional=False))
        brief.clarification_questions = qs[:3]
        brief.open_questions = [q.question for q in qs]
        brief.status = "ready" if not qs else "needs_clarification"
        brief.analysis_method = "llm"
        return brief

    system = (
        "You are ASSET's Requirements Analyst. Extract a structured generation brief. "
        "Return ONLY strict JSON with keys: title, audience, proficiency_level, learning_objectives (list), "
        "module_type (quiz|game|lesson|reading|listening|flashcard|mini_app|video), activities (list), "
        "assessment, feedback, assumptions (list), open_questions (list), clarification_questions (list of {id,question,optional}). "
        "Ask at most 3 clarification questions only for essential missing info. "
        "Do not invent requirements. Preserve original request."
    )
    user_prompt = f"Teacher request: {prompt}\n"
    if module_type:
        user_prompt += f"Explicit format: {module_type}\n"
    if proficiency_level:
        user_prompt += f"Explicit level: {proficiency_level}\n"
    try:
        from app.agents.llm import complete_json
        result = complete_json(system, user_prompt, surface="studio", temperature=0.3, max_tokens=800)
    except Exception:
        return _deterministic_brief(prompt, module_type, proficiency_level)
    data = result.data
    if data.get("_parse_error"):
        return _deterministic_brief(prompt, module_type, proficiency_level)
    from app.schemas.requirements import ClarificationQuestion
    qs_raw = data.get("clarification_questions") or []
    qs = []
    for q in qs_raw[:3]:
        if isinstance(q, dict):
            qs.append(ClarificationQuestion(id=str(q.get("id") or f"q{len(qs)}"), question=str(q.get("question") or ""), optional=bool(q.get("optional", False))))
    mt = module_type or str(data.get("module_type") or "quiz")
    lvl = proficiency_level or str(data.get("proficiency_level") or "Intermediate")
    brief = GenerationBrief(
        title=str(data.get("title") or prompt.strip()[:60]),
        original_request=prompt,
        audience=str(data.get("audience") or "learners"),
        proficiency_level=lvl,
        learning_objectives=[str(x) for x in (data.get("learning_objectives") or [])],
        module_type=mt,
        activities=[str(x) for x in (data.get("activities") or [])],
        assessment=str(data.get("assessment") or ""),
        feedback=str(data.get("feedback") or ""),
        assumptions=[str(x) for x in (data.get("assumptions") or [])],
        open_questions=[str(x) for x in (data.get("open_questions") or [])],
        clarification_questions=qs,
        status="ready" if not qs else "needs_clarification",
        analysis_method="llm",
    )
    return brief
