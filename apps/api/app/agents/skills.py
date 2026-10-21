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

_LESSON_PLAN_PROMPT = (
    "\nLESSON PLAN: the teacher asked for a complete classroom lesson plan — "
    "NOT a quiz and NOT a student activity. Behaviour rules:\n"
    "- Cover the WHOLE lesson: stage sequence fitting the request (for example "
    "warm-up, lead-in, presentation, controlled practice, freer practice, "
    "production, wrap-up — choose stages that fit the stated class time; the "
    "minutes across stages must add up to the requested class time).\n"
    "- `teacher_action` per stage: what the teacher actually does and says, "
    "including conceptual device work: concept-checking questions (CCQs), "
    "rhetorical/eliciting questions students can already answer, and "
    "comprehension-check questions go inside the relevant stage's "
    "`instructions` list, each a single short question.\n"
    "- `materials` must name concrete resources (handout titles, board work, "
    "pictures/slides, video or audio where useful).\n"
    "- `board_plan`: exactly what to write/draw on the board, as bullets.\n"
    "- `assessment`: how the teacher checks the objectives were met "
    "(observable evidence, exit tasks).\n"
    "- `anticipated_problems`: at least three likely problems (technology "
    "failing, faster students already knowing the target, mixing up similar "
    "structures...), each with a concrete fallback.\n"
    "- `extension`: what to do if there is leftover time.\n"
    "- If the recent-conversation transcript shows a lesson plan you already "
    "produced and the teacher asks for \"the rest of it\", a continuation, or "
    "a change, ALWAYS regenerate the FULL updated plan — never a fragment or "
    "an unfinished stage list.\n"
    "- Add an `answer_key` for any handout items inside `materials` or the "
    "relevant stage instructions as '<handout>: answers: ...' lines.\n"
    "Respond ONLY with strict JSON:\n"
    '{"kind": "lesson_plan", "title": "...", "description": "focus and target '
    'group", "level": "A2", "duration_minutes": 90, "objectives": ["By the end '
    'students can ..."], "materials": ["..."], "stages": [{"name": "Warm-up", '
    '"interaction": "pairs", "minutes": 10, "teacher_action": "...", '
    '"learner_activity": "...", "instructions": ["CCQ: ..."]}], '
    '"board_plan": ["..."], "assessment": ["..."], '
    '"anticipated_problems": [{"problem": "...", "fallback": "..."}], '
    '"extension": ["..."], "text_response": "one-line colleague-style summary '
    'of the plan"}'
)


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
        name="lesson_plan",
        subject="english",
        title="Lesson planner",
        description=(
            "A complete classroom lesson plan for teachers — stages, timing, "
            "materials, board plan, assessment and contingencies."
        ),
        mode=MODE_STRUCTURED,
        kind="lesson_plan",
        triggers=(
            "lesson plan",
            "lesson planner",
            "lesson planning",
            "plan a lesson",
            "plan the lesson",
            "plan my lesson",
            "scheme of work",
            "teaching plan",
        ),
        prompt=_LESSON_PLAN_PROMPT,
    )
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
            "unscramble",
            "jumble",
            "word puzzle",
            "sentence builder",
            "sentence scramble",
            "word order",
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

_VOCAB_PROMPT = (
    "\nVOCABULARY IN CONTEXT: the learner wants vocabulary practice.\n"
    "Produce exactly 3 multiple-choice items. Each item shows the target word in a "
    "short, natural sentence and asks what it means (or which word fits the gap). "
    "Each question MUST have id, question, options (4), answer (the exact option "
    "string), explanation (max 15 words) and skill ('Vocabulary').\n"
    "Respond ONLY with strict JSON:\n"
    '{"kind": "mcq", "text_response": "reply", "title": "...", "description": "...", '
    '"questions": []}'
)

_READING_PROMPT = (
    "\nREADING COMPREHENSION: the learner wants a reading exercise.\n"
    "Write ONE short passage (60-120 words) on the requested topic and put it in "
    "`text_response`, then produce exactly 3 multiple-choice comprehension questions "
    "about that passage. Each question MUST have id, question, options (4), answer "
    "(the exact option string), explanation (max 15 words) and skill ('Reading').\n"
    "Respond ONLY with strict JSON:\n"
    '{"kind": "mcq", "text_response": "<the passage>", "title": "...", '
    '"description": "...", "questions": []}'
)

_TRANSFORM_PROMPT = (
    "\nSENTENCE TRANSFORMATION: the learner wants rewriting practice.\n"
    "Produce exactly 3 multiple-choice items. Each item shows a source sentence and "
    "asks which rewrite is correct — for example changing register, voice, or "
    "emphasis. Each question MUST have id, question, options (4), answer (the exact "
    "option string), explanation (max 15 words) and skill ('Transformation').\n"
    "Respond ONLY with strict JSON:\n"
    '{"kind": "mcq", "text_response": "reply", "title": "...", "description": "...", '
    '"questions": []}'
)

register(
    Skill(
        name="vocab",
        subject="english",
        title="Vocabulary in context",
        description="Graded items on what words mean in real sentences.",
        mode=MODE_STRUCTURED,
        kind="mcq",
        triggers=(
            "vocabulary",
            "vocab",
            "word meanings",
            "word meaning",
            "learn new words",
            "new words",
            "synonyms",
        ),
        prompt=_VOCAB_PROMPT,
    )
)

register(
    Skill(
        name="reading",
        subject="english",
        title="Reading comprehension",
        description="A short passage with comprehension questions.",
        mode=MODE_STRUCTURED,
        kind="mcq",
        triggers=(
            "reading comprehension",
            "comprehension",
            "reading passage",
            "read a passage",
            "reading practice",
            "reading exercise",
        ),
        prompt=_READING_PROMPT,
    )
)

register(
    Skill(
        name="transform",
        subject="english",
        title="Sentence transformation",
        description="Choose the correct rewrite (register, voice, emphasis).",
        mode=MODE_STRUCTURED,
        kind="mcq",
        triggers=(
            "sentence transformation",
            "transform the sentence",
            "rewrite the sentence",
            "paraphrase drill",
            "rephrase drill",
        ),
        prompt=_TRANSFORM_PROMPT,
    )
)

_FILL_BLANK_PROMPT = (
    "\nFILL IN THE BLANK: the learner wants cloze practice.\n"
    "Produce exactly 3 multiple-choice items. Each `question` is ONE complete sentence "
    "with exactly one gap written as four underscores (____) — for example "
    "'She has ____ in Berlin for six years.' Each item MUST have id, question, options "
    "(4 — exactly one of them fits the gap grammatically in the blank), answer (the "
    "exact option string that fills it), explanation (max 15 words naming the rule) and "
    "skill ('Fill in the blank'). Never put the answer words inside the sentence itself.\n"
    "Respond ONLY with strict JSON:\n"
    '{"kind": "mcq", "text_response": "reply", "title": "...", "description": "...", '
    '"questions": []}'
)

register(
    Skill(
        name="fill_blank",
        subject="english",
        title="Fill in the blank",
        description="Cloze items: choose the word that completes the sentence.",
        mode=MODE_STRUCTURED,
        kind="mcq",
        triggers=(
            r"fill[- ]in[- ]the[- ]blanks?",
            "fill in the gap",
            "fill the gap",
            "gap fill",
            "gap-fill",
            "cloze",
            "complete the sentence",
            "complete the sentences",
        ),
        prompt=_FILL_BLANK_PROMPT,
    )
)

register(
    Skill(
        name="tutor",
        subject="english",
        title="Tutor",
        description=(
            "Open conversation on any topic — literature, culture, work, ideas — plus "
            "on-request practice. The default skill."
        ),
        mode=MODE_CONVERSATION,
    )
)
