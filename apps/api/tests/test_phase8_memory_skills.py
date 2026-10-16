"""Phase 8 — agent memory store, spaced repetition and the skill registry."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.agents import orchestrator, skills
from app.agents.skills import Skill, SkillContext
from app.db.session import SessionLocal
from app.models.practice import PracticeQuestion
from app.models.progress import AgentMemory, SkillMastery
from app.models.user import User
from app.services import memory_service, progress_service

API = "/api/v1"
P8_EMAIL = "phase8@test.io"
pytestmark = pytest.mark.anyio


def _user_by_email(email: str) -> User:
    db = SessionLocal()
    try:
        return db.query(User).filter(User.email == email).one()
    finally:
        db.close()


@pytest.fixture
async def p8(client) -> tuple[int, str]:
    """An isolated learner (id, token) so these tests never see other files' rows.

    The test database is created once per session, so sharing ``learner@test.io``
    would leak mastery/memory rows between tests. Signup is best-effort (it 400s
    once the user exists); login is what we actually need.
    """
    await client.post(
        f"{API}/auth/signup",
        json={"name": "phase8 user", "email": P8_EMAIL, "password": "password123", "role": "learner"},
    )
    res = await client.post(
        f"{API}/auth/login", json={"email": P8_EMAIL, "password": "password123"}
    )
    token = res.json()["tokens"]["access_token"]
    return _user_by_email(P8_EMAIL).id, token


# --- skill registry ----------------------------------------------------------


def test_registry_preserves_quiz_and_game_intents():
    """The registry must reproduce the previous regex behaviour exactly."""
    assert orchestrator.wants_quiz("Quiz me on travel words")
    assert orchestrator.wants_quiz("let's play a word game")
    assert not orchestrator.wants_quiz("hello, how are you?")
    assert orchestrator.wants_game("let's play a word game")
    assert orchestrator.wants_game("start a drag and drop sentence game")
    assert not orchestrator.wants_game("Quiz me on travel words")
    # Deliberately strict: bare "practice" must not hijack a chat turn.
    assert not orchestrator.wants_quiz("I want to practice speaking")


def test_match_routes_to_the_right_skill():
    assert skills.match("Quiz me on travel words").name == "quiz"
    assert skills.match("let's unscramble a sentence").name == "word_order"
    assert skills.match("give me a math drill").name == "math_drill"
    assert skills.match("hi, how are you?") is None


def test_a_skill_can_be_outside_english():
    skill = skills.match("arithmetic practice please")
    assert skill is not None
    assert skill.subject == "math"
    assert skill.mode == "structured"


def test_new_skill_needs_no_orchestrator_change():
    """Registering a skill is enough for the agent to accept it."""
    phrase = "give me a conjugation drill"
    assert not orchestrator.wants_quiz(phrase)  # unknown capability today

    custom = Skill(
        name="spanish_drill",
        subject="spanish",
        title="Spanish conjugation drill",
        description="Conjugation practice in Spanish.",
        mode="structured",
        kind="mcq",
        triggers=("conjugation drill",),
    )
    try:
        skills.register(custom)
        assert orchestrator.wants_quiz(phrase)  # picked up with no orchestrator edit
        assert skills.match(phrase).name == "spanish_drill"
    finally:
        skills.unregister("spanish_drill")

    assert not orchestrator.wants_quiz(phrase)  # cleanly removed again


def test_math_drill_is_deterministic_and_needs_no_model():
    """A handler skill answers instantly — no provider call (AI key is unset)."""
    payload, meta = orchestrator.structured_turn(
        prompt="give me a math drill",
        level="Beginner",
        name="Ada",
        goals=None,
        interests=None,
    )
    assert meta["deterministic"] is True
    assert meta["skill"] == "math_drill"
    assert payload.kind == "mcq"
    assert len(payload.questions) == 3
    for question in payload.questions:
        assert len(question.options) == 4
        assert question.answer in question.options
        assert question.skill and question.skill.startswith("Math")


def test_math_drill_handler_is_stable_in_shape():
    handler = skills.get("math_drill").handler
    first = handler(SkillContext(text="math drill"))
    second = handler(SkillContext(text="math drill"))
    assert len(first.questions) == len(second.questions) == 3
    for question in first.questions:
        assert len(question.options) == 4
        assert question.answer in question.options


# --- spaced repetition -------------------------------------------------------


def test_schedule_review_widens_then_resets():
    mastery = SkillMastery(
        learner_id=1, skill="Past Perfect", score=0, attempts=0, correct=0,
        interval_days=0, ease=2.5,
    )
    progress_service.schedule_review(mastery, is_correct=True)
    assert (mastery.interval_days, mastery.score) == (1, 8)
    assert mastery.ease > 2.5
    assert mastery.due_at is not None

    progress_service.schedule_review(mastery, is_correct=True)
    assert mastery.interval_days == 3

    progress_service.schedule_review(mastery, is_correct=True)
    assert mastery.interval_days > 3  # interval × ease

    score_before = mastery.score
    ease_before = mastery.ease
    progress_service.schedule_review(mastery, is_correct=False)
    assert mastery.interval_days == 1  # a mistake resets the schedule
    assert mastery.score == score_before - progress_service.MASTERY_STEP
    assert mastery.ease < ease_before


def test_schedule_review_clamps_and_tolerates_unflushed_defaults():
    # A freshly constructed (never flushed) row reads back None from the columns,
    # so the schedule must normalise rather than crash.
    fresh = SkillMastery(learner_id=1, skill="Fresh")
    progress_service.schedule_review(fresh, is_correct=True)
    assert fresh.interval_days == 1 and fresh.score == progress_service.MASTERY_STEP

    low = SkillMastery(learner_id=1, skill="A", score=0, attempts=0, correct=0, ease=1.3)
    progress_service.schedule_review(low, is_correct=False)
    assert low.score == 0 and low.ease == progress_service.EASE_MIN

    high = SkillMastery(learner_id=1, skill="B", score=96, attempts=0, correct=0, ease=3.0)
    progress_service.schedule_review(high, is_correct=True)
    assert high.score == 100 and high.ease == progress_service.EASE_MAX


async def test_due_skills_lists_overdue_only(client, p8):
    learner_id, _ = p8
    now = datetime.now(timezone.utc)
    db = SessionLocal()
    try:
        db.add(
            SkillMastery(
                learner_id=learner_id, skill="Overdue", score=20, attempts=1,
                correct=0, due_at=now - timedelta(days=1),
            )
        )
        db.add(
            SkillMastery(
                learner_id=learner_id, skill="Scheduled", score=80, attempts=1,
                correct=1, due_at=now + timedelta(days=3),
            )
        )
        db.commit()
        due = memory_service.due_skills(db, learner_id=learner_id)
    finally:
        db.close()
    names = [m.skill for m in due]
    assert names == ["Overdue"]


# --- memory store ------------------------------------------------------------


async def test_add_memory_dedupes_and_refreshes(client, p8):
    learner_id, _ = p8
    db = SessionLocal()
    try:
        first = memory_service.add_memory(
            db, learner_id=learner_id, kind="error", content="Struggles with Articles."
        )
        second = memory_service.add_memory(
            db, learner_id=learner_id, kind="error", content="Struggles with Articles."
        )
        rows = db.scalars(
            select(AgentMemory).where(AgentMemory.learner_id == learner_id)
        ).all()
    finally:
        db.close()
    assert first.id == second.id  # refreshed, not duplicated
    assert len(rows) == 1
    assert second.uses == 1


async def test_add_memory_rejects_unknown_kind(client, p8):
    learner_id, _ = p8
    db = SessionLocal()
    try:
        with pytest.raises(ValueError):
            memory_service.add_memory(db, learner_id=learner_id, kind="daydream", content="x")
    finally:
        db.close()


async def test_retrieve_prefers_relevant_and_important(client, p8):
    learner_id, _ = p8
    db = SessionLocal()
    try:
        memory_service.add_memory(
            db, learner_id=learner_id, kind="preference",
            content="Prefers short explanations.", importance=5,
        )
        memory_service.add_memory(
            db, learner_id=learner_id, kind="semantic",
            content="Has mastered past perfect tense.", importance=2,
        )
        top = memory_service.retrieve(
            db, learner_id=learner_id, query="past perfect tense questions"
        )
        top_content = top[0].content if top else ""
    finally:
        db.close()
    assert top_content
    assert "past perfect" in top_content.lower()


async def test_consolidate_folds_repeated_errors(client, p8):
    learner_id, _ = p8
    db = SessionLocal()
    try:
        for index in range(3):
            memory_service.add_memory(
                db, learner_id=learner_id, kind="error",
                content=f"Missed an Idioms question #{index}.",
                skill="Idioms", importance=2,
            )
        made = memory_service.consolidate(db, learner_id=learner_id)
        remaining = db.scalars(
            select(AgentMemory).where(
                AgentMemory.learner_id == learner_id,
                AgentMemory.kind == "error",
                AgentMemory.skill == "Idioms",
            )
        ).all()
        semantic = db.scalars(
            select(AgentMemory).where(
                AgentMemory.learner_id == learner_id,
                AgentMemory.kind == "semantic",
                AgentMemory.skill == "Idioms",
            )
        ).all()
    finally:
        db.close()
    assert made == 1
    assert remaining == []  # episodes folded away
    assert any("Recurring difficulty with Idioms" in m.content for m in semantic)


async def test_render_context_includes_due_skills_and_memory(client, p8):
    learner_id, _ = p8
    db = SessionLocal()
    try:
        db.add(
            SkillMastery(
                learner_id=learner_id, skill="Phrasal Verbs", score=15, attempts=1,
                correct=0, due_at=datetime.now(timezone.utc) - timedelta(hours=1),
            )
        )
        db.commit()
        memory_service.add_memory(
            db, learner_id=learner_id, kind="preference",
            content="Likes football analogies.", importance=4,
        )
        context = memory_service.render_context(db, learner_id=learner_id, query="review")
    finally:
        db.close()
    assert context is not None
    assert "Due for review" in context
    assert "Phrasal Verbs" in context
    assert "football analogies" in context


# --- integration: grading feeds memory ---------------------------------------


async def test_graded_mistake_writes_an_episodic_memory(client, p8):
    learner_id, token = p8
    db = SessionLocal()
    try:
        question = PracticeQuestion(
            learner_id=learner_id,
            session_id="phase8",
            position=0,
            skill="Conditionals",
            question="If I ___ rich, I would travel.",
            options=json.dumps(["were", "was"]),
            answer="were",
            explanation="Hypothetical: subjunctive.",
        )
        db.add(question)
        db.commit()
        question_id = question.id
    finally:
        db.close()

    headers = {"Authorization": f"Bearer {token}"}
    await client.post(
        f"{API}/quiz/practice/{question_id}/answer",
        json={"selected": "was"},
        headers=headers,
    )

    db = SessionLocal()
    try:
        memories = db.scalars(
            select(AgentMemory).where(
                AgentMemory.learner_id == learner_id, AgentMemory.kind == "error"
            )
        ).all()
        mastery = db.scalars(
            select(SkillMastery).where(
                SkillMastery.learner_id == learner_id,
                SkillMastery.skill == "Conditionals",
            )
        ).one()
    finally:
        db.close()

    assert any("Conditionals" in m.content for m in memories)
    assert mastery.due_at is not None  # a review date was scheduled
