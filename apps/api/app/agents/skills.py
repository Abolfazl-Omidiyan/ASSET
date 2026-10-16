"""Declarative skill registry (Phase 8B).

A *skill* is a capability the agent can offer. Instead of hardcoding intent
regexes and prompt branches in the orchestrator, every capability is declared
here as data::

    Skill(
        name="word_order",
        subject="english",
        mode="structured",
        kind="word_order",
        triggers=("word game", "unscramble", ...),
        prompt="<instructions sent to the model>",
    )

Adding a capability — even one outside English — is therefore a matter of
registering an entry, *not* editing :mod:`app.agents.orchestrator`. A skill may
also carry a ``handler`` that produces the payload deterministically (no model
call), which is how the arithmetic drill below works.

``match()`` reproduces the previous regex behaviour exactly, so existing
``wants_quiz`` / ``wants_game`` semantics are preserved.
"""

from __future__ import annotations

import random
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass

from app.schemas.agent import AgentPayload, Question

MODE_CONVERSATION = "conversation"
MODE_STRUCTURED = "structured"


@dataclass(frozen=True)
class SkillContext:
    """Everything a deterministic handler might need."""

    text: str
    level: str = "Beginner"
    name: str = "learner"


@dataclass(frozen=True)
class Skill:
    name: str
    subject: str
    title: str
    description: str
    mode: str
    # regex alternatives; any match routes the turn here (case-insensitive)
    triggers: tuple[str, ...] = ()
    # structured activities carry the activity kind ("mcq" | "word_order")
    kind: str | None = None
    # instructions injected into the tutor prompt for generative skills
    prompt: str = ""
    # optional deterministic producer (no LLM) for this skill
    handler: Callable[[SkillContext], AgentPayload] | None = None

    def matches(self, text: str) -> bool:
        if not self.triggers:
            return False
        pattern = r"\b(" + "|".join(self.triggers) + r")\b"
        return re.search(pattern, text or "", re.IGNORECASE) is not None


# --- Registry ----------------------------------------------------------------

_REGISTRY: dict[str, Skill] = {}


def register(skill: Skill) -> Skill:
    """Add (or replace) a skill. Registration order sets match priority."""
    _REGISTRY[skill.name] = skill
    return skill


def unregister(name: str) -> None:
    _REGISTRY.pop(name, None)


def get(name: str) -> Skill | None:
    return _REGISTRY.get(name)


def all_skills() -> list[Skill]:
    return list(_REGISTRY.values())


def __iter__() -> Iterator[Skill]:  # pragma: no cover - convenience only
    return iter(_REGISTRY.values())


def match(text: str) -> Skill | None:
    """First registered skill whose triggers fire; ``None`` for plain chat."""
    for skill in _REGISTRY.values():
        if skill.matches(text):
            return skill
    return None


def structured(text: str) -> Skill | None:
    """The structured (non-conversational) skill this text asks for, if any."""
    skill = match(text)
    return skill if skill and skill.mode == MODE_STRUCTURED else None


def default() -> Skill:
    return _REGISTRY["tutor"]


# --- Deterministic handlers --------------------------------------------------


def _build_options(answer: int, rng: random.Random) -> list[str]:
    """Four unique numeric options that always include the correct answer."""
    options = {answer}
    while len(options) < 4:
        delta = rng.choice([-10, -2, -1, 1, 2, 10])
        candidate = answer + delta
        if candidate < 0:
            continue
        options.add(candidate)
    values = [str(v) for v in options]
    rng.shuffle(values)
    return values


def _math_drill(ctx: SkillContext) -> AgentPayload:
    """Deterministic arithmetic practice — a working skill with no subject = English."""
    rng = random.Random()
    questions: list[Question] = []
    for index in range(1, 4):
        operation = rng.choice(["+", "-", "×"])
        if operation == "×":
            a, b = rng.randint(2, 12), rng.randint(2, 12)
            answer = a * b
            label = "Multiplication"
        elif operation == "+":
            a, b = rng.randint(10, 89), rng.randint(10, 89)
            answer = a + b
            label = "Addition"
        else:
            a, b = rng.randint(30, 99), rng.randint(1, 29)
            answer = a - b
            label = "Subtraction"
        questions.append(
            Question(
                id=index,
                question=f"{a} {operation} {b} = ?",
                options=_build_options(answer, rng),
                answer=str(answer),
                explanation=f"{a} {operation} {b} = {answer}.",
                skill=f"Math: {label}",
            )
        )
    return AgentPayload(
        title="Math drill",
        description="Quick arithmetic practice.",
        text_response="Here's a quick math drill — pick the correct answer.",
        kind="mcq",
        questions=questions,
    )


# --- Built-in skills ---------------------------------------------------------

_QUIZ_PROMPT = (
    "\nBEHAVIOR RULES:\n"
    "Produce exactly 3 multiple-choice questions. Each question MUST have "
    "id, question, options (4), answer (the exact option string), explanation and "
    "skill. Keep every `explanation` under 15 words.\n"
    "Respond ONLY with strict JSON:\n"
    '{"kind": "mcq", "text_response": "reply", "title": "...", '
    '"description": "...", "questions": []}'
)

_WORD_ORDER_PROMPT = (
    "\nWORD-ORDER GAME: the learner wants an interactive word game.\n"
    "Produce exactly 3 word-order items. For each item:\n"
    "- `question`: a short instruction, e.g. 'Arrange the words to make a sentence.'\n"
    "- `answer`: ONE correct, natural English sentence (3-8 words)\n"
    "- `explanation`: why this word order is right (max 15 words)\n"
    "- `skill`: 'Word order'\n"
    "Do NOT include `options` — the server shuffles the words itself.\n"
    'Respond ONLY with strict JSON: {"kind": "word_order", "text_response": "reply", '
    '"title": "...", "description": "...", "questions": [{"id": 1, "question": "...", '
    '"answer": "...", "explanation": "...", "skill": "Word order"}]}'
)

register(
    Skill(
        name="quiz",
        subject="english",
        title="Graded quiz",
        description="A 3-question multiple-choice quiz on the requested topic.",
        mode=MODE_STRUCTURED,
        kind="mcq",
        triggers=(
            "quiz",
            "quizzes",
            "test me",
            "exam",
            "assess me",
            "grade me",
            r"multiple[- ]choice",
            "mcq",
        ),
        prompt=_QUIZ_PROMPT,
    )
)

register(
    Skill(
        name="word_order",
        subject="english",
        title="Word-order game",
        description="Drag-and-drop sentence building from shuffled words.",
        mode=MODE_STRUCTURED,
        kind="word_order",
        triggers=(
            "word game",
            "wordgame",
            "hangman",
            "unscramble",
            "jumble",
            "anagram",
            "word puzzle",
            "sentence builder",
            "sentence scramble",
            "word order",
            "fill in the blank",
            "play a game",
            "play a word",
            "drag and drop",
        ),
        prompt=_WORD_ORDER_PROMPT,
    )
)

register(
    Skill(
        name="math_drill",
        subject="math",
        title="Math drill",
        description="Deterministic arithmetic practice (no model call).",
        mode=MODE_STRUCTURED,
        kind="mcq",
        triggers=(
            "math drill",
            "maths drill",
            "math practice",
            "maths practice",
            "arithmetic",
            "mental math",
            "calculate",
        ),
        handler=_math_drill,
    )
)

register(
    Skill(
        name="tutor",
        subject="english",
        title="Tutor",
        description="Conversational tutoring — the default skill.",
        mode=MODE_CONVERSATION,
    )
)
