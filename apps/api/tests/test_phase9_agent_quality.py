"""Phase 9 regression tests: fair grading and a non-fixating, role-aware tutor.

Three user-visible bugs are pinned here:

* a valid alternative word order was graded wrong, because grading compared the
  learner's sentence to a single stored string;
* the tutor prompt hardcoded "Professional English mastery" / "General technology
  & business" and replayed stored weaknesses on every turn, which made the agent
  drag every conversation back to word order;
* a teacher account was prompted as a learner and accumulated learner weaknesses.
"""

from __future__ import annotations

import json

import pytest

from app.agents import judge, orchestrator, skills
from app.db.session import SessionLocal
from app.models.practice import PracticeQuestion
from app.models.user import User
from app.services import quiz_service
from app.services.grading import (
    _shuffled_tokens,
    is_word_order_attempt,
    same_word_order,
    sentence_tokens,
)

API = "/api/v1"
pytestmark = pytest.mark.anyio

# The exact pair a learner hit in the wild: same nine words, two valid orders.
KEY = "The CEO outlined the strategic vision for sustainable growth."
VALID_ALT = "The CEO outlined the vision for sustainable strategic growth."
NONSENSE = "They every evening watch TV."


def _user_by_email(email: str) -> User:
    db = SessionLocal()
    try:
        return db.query(User).filter(User.email == email).one()
    finally:
        db.close()


# --- Fair word-order grading -------------------------------------------------


def test_sentence_tokens_ignores_case_whitespace_and_punctuation():
    assert sentence_tokens("She reads books every evening.") == [
        "she",
        "reads",
        "books",
        "every",
        "evening",
    ]
    assert sentence_tokens("Hello,   world!") == ["hello", "world"]
    assert sentence_tokens("") == []


def test_is_word_order_attempt_detects_reorderings():
    assert is_word_order_attempt(VALID_ALT, KEY) is True
    # Different words, or a different word count, is not a reordering.
    assert is_word_order_attempt("The CEO outlined a plan.", KEY) is False
    assert is_word_order_attempt("", KEY) is False
    # A single-word answer is never a rebuilt sentence.
    assert is_word_order_attempt("growth", "growth") is False


def test_grade_accepts_alternative_when_judge_approves(monkeypatch):
    monkeypatch.setattr(quiz_service, "judge_word_order", lambda **kw: (True, "valid order"))
    assert quiz_service._grade(VALID_ALT, KEY) == (True, True)


def test_grade_rejects_alternative_when_judge_disagrees(monkeypatch):
    monkeypatch.setattr(quiz_service, "judge_word_order", lambda **kw: (False, ""))
    assert quiz_service._grade(NONSENSE, KEY) == (False, False)


def test_grade_exact_match_never_calls_the_judge(monkeypatch):
    def _boom(**kw):  # pragma: no cover - must never run
        raise AssertionError("judge called for an exact match")

    monkeypatch.setattr(quiz_service, "judge_word_order", _boom)
    assert quiz_service._grade(KEY, KEY) == (True, False)


def test_same_word_order_ignores_punctuation_and_case():
    assert same_word_order("she reads books every evening", "She reads books every evening.") is True
    assert same_word_order("They every evening watch TV", "They watch TV every evening.") is False
    assert same_word_order("", "They watch TV every evening.") is False


def test_final_punctuation_is_detached_from_the_last_word():
    """The full stop must not be glued to a word that is then free to move."""
    tokens = _shuffled_tokens("She finished the report yesterday.")
    assert sorted(tokens) == ["She", "finished", "report", "the", "yesterday"]
    assert "." not in "".join(tokens)
    # Internal punctuation is preserved so commas stay meaningful.
    assert set(_shuffled_tokens("After analysing trends, we revised the plan.")) == {
        "After",
        "analysing",
        "trends,",
        "we",
        "revised",
        "the",
        "plan",
    }


def test_grade_free_when_only_punctuation_differs(monkeypatch):
    def _boom(**kw):  # pragma: no cover - must never run
        raise AssertionError("judge called for a punctuation-only difference")

    monkeypatch.setattr(quiz_service, "judge_word_order", _boom)
    # Assembled order matches the key but the full stop is absent.
    assert quiz_service._grade(
        "The CEO outlined the strategic vision for sustainable growth", KEY
    ) == (True, False)


def test_judge_disabled_by_setting(monkeypatch):
    monkeypatch.setattr(judge.settings, "word_order_judge_enabled", False)
    assert judge.judge_word_order(sentence=VALID_ALT, reference=KEY) == (False, "")


def test_judge_failure_is_swallowed(monkeypatch):
    def _boom(*a, **kw):
        raise RuntimeError("provider down")

    monkeypatch.setattr(judge, "complete_json", _boom)
    assert judge.judge_word_order(sentence=VALID_ALT, reference=KEY) == (False, "")


def test_judge_tidy_adds_a_final_stop_and_leaves_case_alone():
    """Capitalisation is declared irrelevant in the prompt, not rewritten here.

    Rewriting it once turned a valid fronted adverbial ("yesterday She finished
    the report") into a mid-sentence capital that the judge read as an error.
    """
    assert judge._tidy("yesterday She finished the report") == "yesterday She finished the report."
    assert judge._tidy("She reads books every evening.") == "She reads books every evening."
    assert judge._tidy("  Hi  ") == "Hi."
    assert judge._tidy("") == ""


async def test_api_reports_accepted_alternative(client, learner_token, monkeypatch):
    """End-to-end: a valid alternative order exits the API as correct."""
    learner = _user_by_email("learner@test.io")
    db = SessionLocal()
    try:
        pq = PracticeQuestion(
            learner_id=learner.id,
            session_id="phase9",
            position=0,
            skill="Word order",
            question="Arrange the words to make a sentence.",
            options=json.dumps(KEY.split()),
            answer=KEY,
            explanation="Modifier placement.",
        )
        db.add(pq)
        db.commit()
        question_id = pq.id
    finally:
        db.close()

    monkeypatch.setattr(quiz_service, "judge_word_order", lambda **kw: (True, "both are valid"))
    h = {"Authorization": f"Bearer {learner_token}"}
    res = await client.post(
        f"{API}/quiz/practice/{question_id}/answer",
        json={"selected": VALID_ALT},
        headers=h,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["is_correct"] is True
    assert body["accepted_alternative"] is True
    assert body["correct_answer"] == KEY


# --- Tutor prompt: no fixation, role aware -----------------------------------


def test_tutor_prompt_does_not_invent_goals_or_interests():
    prompt = orchestrator._tutor_system_prompt(
        level="B1", name="Sam", goals=None, interests=None, memory_context=None
    )
    assert "Professional English mastery" not in prompt
    assert "General technology & business" not in prompt


def test_tutor_prompt_forbids_steering_to_word_order():
    prompt = orchestrator._tutor_system_prompt(
        level="B1", name="Sam", goals=None, interests=None, memory_context=None
    )
    assert "Never steer" in prompt
    assert "word order" in prompt.lower()


def test_tutor_prompt_labels_memory_as_background():
    prompt = orchestrator._tutor_system_prompt(
        level="B1",
        name="Sam",
        goals=None,
        interests=None,
        memory_context="Needs work on Word order",
    )
    assert "reference only" in prompt
    assert "never mention them" in prompt
    # The raw weakness is still available, just framed as reference material.
    assert "Needs work on Word order" in prompt


def test_teacher_gets_a_teaching_assistant_prompt():
    prompt = orchestrator._tutor_system_prompt(
        level="B1",
        name="Ali",
        goals=None,
        interests=None,
        memory_context=None,
        role="teacher",
    )
    assert "teaching assistant" in prompt
    assert "do not quiz the teacher" in prompt
    assert "tutoring Ali" not in prompt


def test_stream_tutor_reply_accepts_role():
    """The streaming path must accept the same role plumbing (no network here)."""
    import inspect

    assert "role" in inspect.signature(orchestrator.stream_tutor_reply).parameters


# --- Skill registry breadth + trigger fixes ----------------------------------


def test_fill_in_the_blank_routes_to_its_own_skill():
    """The handoff lists fill-in-the-blank as an activity; it must not fall through."""
    skill = skills.structured("give me a fill in the blank exercise")
    assert skill is not None
    assert skill.name == "fill_blank"
    assert skill.kind == "mcq"
    assert skills.structured("fill-in-the-blank please").name == "fill_blank"
    assert skills.structured("some cloze practice").name == "fill_blank"


def test_unscramble_still_routes_to_word_order():
    assert skills.structured("let's unscramble a sentence").name == "word_order"


def test_new_skills_are_registered_and_routable():
    names = {s.name for s in skills.all_skills()}
    assert {"vocab", "reading", "transform", "fill_blank"}.issubset(names)
    assert skills.structured("vocabulary practice").name == "vocab"
    assert skills.structured("give me reading comprehension").name == "reading"
    assert skills.structured("sentence transformation drill").name == "transform"


def test_open_conversation_is_not_a_structured_skill():
    """Chat about a story must not be hijacked into an activity."""
    for message in (
        "let's chat about a Chekhov story",
        "I'd like to talk about my day",
        "what do you think of that ending?",
    ):
        assert orchestrator.wants_quiz(message) is False
