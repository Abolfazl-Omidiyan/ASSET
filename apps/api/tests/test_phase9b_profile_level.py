"""Phase 9b: the learner owns their proficiency level, and the agent speaks at it.

The reported bug was that a learner could not change their level at all — the
profile rendered it read-only and the save handler never sent it — and that the
tutor replied in one fixed register regardless of level.

These tests pin the whole chain: the profile API accepts a level, a chosen level
is pinned against the adaptive engine, handing control back still adapts, and the
prompt actually carries per-level speaking instructions.
"""

from __future__ import annotations

import pytest

from app.agents import orchestrator
from app.db.session import SessionLocal
from app.models.user import User
from app.schemas.progress import ProgressOut
from app.services import adaptive, progress_service, quiz_service

API = "/api/v1"
pytestmark = pytest.mark.anyio

# Enough sustained accuracy to trigger a promotion (settings: 10 attempts / 85%).
STRONG = ProgressOut(
    total_attempts=40,
    correct_attempts=38,
    accuracy=95,
    streak=6,
    xp=380,
    skills=[],
)


def _fresh_learner(email: str, *, level: str = "Intermediate", locked: bool = False) -> tuple:
    """Return ``(db, learner)`` with the learner attached to ``db``."""
    db = SessionLocal()
    existing = db.query(User).filter(User.email == email).one_or_none()
    if existing is not None:
        db.delete(existing)
        db.commit()
    learner = User(
        name="Level tester",
        email=email,
        password_hash="x",
        role="learner",
        level=level,
        level_locked=locked,
    )
    db.add(learner)
    db.commit()
    db.refresh(learner)
    return db, learner


# --- API: the level is editable ----------------------------------------------


async def test_learner_can_change_their_level(client, learner_token):
    h = {"Authorization": f"Bearer {learner_token}"}
    res = await client.patch(f"{API}/users/me", json={"level": "Advanced"}, headers=h)
    assert res.status_code == 200
    body = res.json()
    assert body["level"] == "Advanced"


async def test_a_chosen_level_is_pinned_by_default(client, learner_token):
    h = {"Authorization": f"Bearer {learner_token}"}
    res = await client.patch(f"{API}/users/me", json={"level": "Beginner"}, headers=h)
    assert res.status_code == 200
    # Choosing a level by hand must not be silently undone by the adaptive engine.
    assert res.json()["level_locked"] is True


async def test_control_can_be_handed_back_to_the_engine(client, learner_token):
    h = {"Authorization": f"Bearer {learner_token}"}
    await client.patch(f"{API}/users/me", json={"level": "Advanced"}, headers=h)
    res = await client.patch(f"{API}/users/me", json={"level_locked": False}, headers=h)
    assert res.status_code == 200
    body = res.json()
    assert body["level_locked"] is False
    # Unlocking must not itself move the level.
    assert body["level"] == "Advanced"


async def test_editing_goals_leaves_the_level_alone(client, learner_token):
    h = {"Authorization": f"Bearer {learner_token}"}
    await client.patch(f"{API}/users/me", json={"level": "Intermediate"}, headers=h)
    res = await client.patch(f"{API}/users/me", json={"goals": "Pass the IELTS"}, headers=h)
    assert res.status_code == 200
    body = res.json()
    # An unrelated edit must not disturb the level or its pin.
    assert body["level"] == "Intermediate"
    assert body["level_locked"] is True
    assert body["goals"] == "Pass the IELTS"


async def test_an_unknown_level_is_rejected(client, learner_token):
    h = {"Authorization": f"Bearer {learner_token}"}
    res = await client.patch(f"{API}/users/me", json={"level": "Fluent-ish"}, headers=h)
    assert res.status_code == 422


async def test_signed_up_learners_report_an_unlocked_level(client):
    await client.post(
        f"{API}/auth/signup",
        json={
            "name": "Fresh learner",
            "email": "fresh.level@test.io",
            "password": "password123",
            "role": "learner",
        },
    )
    login = await client.post(
        f"{API}/auth/login",
        json={"email": "fresh.level@test.io", "password": "password123"},
    )
    user = login.json()["user"]
    assert user["level_locked"] is False


# --- The adaptive engine respects the pin ------------------------------------


def test_a_pinned_level_survives_strong_performance(monkeypatch):
    db, learner = _fresh_learner("pinned@test.io", level="Intermediate", locked=True)
    try:
        monkeypatch.setattr(progress_service, "get_progress", lambda *a, **kw: STRONG)
        result = quiz_service._finalize(db, learner, is_correct=True, skill="Grammar", given_answer="x")
        assert result.level == "Intermediate"
        assert result.level_changed is False
        assert learner.level == "Intermediate"
    finally:
        db.close()


def test_an_unpinned_level_is_still_promoted(monkeypatch):
    db, learner = _fresh_learner("unpinned@test.io", level="Intermediate", locked=False)
    try:
        monkeypatch.setattr(progress_service, "get_progress", lambda *a, **kw: STRONG)
        result = quiz_service._finalize(db, learner, is_correct=True, skill="Grammar", given_answer="x")
        assert result.level == "Advanced"
        assert result.level_changed is True
    finally:
        db.close()


def test_the_policy_itself_is_unchanged():
    """Guard rail: the pin lives in the caller, not in the pure policy."""
    assert adaptive.evaluate_level_change(
        current_level="Intermediate", total_attempts=40, accuracy=95
    ) == ("Advanced", True)


# --- The agent speaks at the learner's level ---------------------------------


def test_prompt_carries_level_specific_speaking_instructions():
    prompts = {
        level: orchestrator._tutor_system_prompt(
            level=level, name="Sam", goals=None, interests=None, memory_context=None
        )
        for level in orchestrator._LEVEL_VOICE
    }
    assert set(prompts) == {"Beginner", "Intermediate", "Advanced"}
    assert "12 words" in prompts["Beginner"]
    assert "idiom" in prompts["Intermediate"]
    assert "Do not simplify" in prompts["Advanced"] or "do not simplify" in prompts["Advanced"]
    # The three registers must actually differ, not just repeat the level name.
    assert len(set(prompts.values())) == 3


def test_prompt_names_the_level_and_the_i_plus_one_rule():
    prompt = orchestrator._tutor_system_prompt(
        level="Beginner",
        name="Sam",
        goals="Small talk with colleagues",
        interests="Football",
        memory_context=None,
    )
    assert "Learner level: Beginner" in prompt
    assert "A1-A2" in prompt
    assert "i+1" in prompt
    assert "Small talk with colleagues" in prompt


def test_an_unknown_level_still_produces_a_usable_prompt():
    prompt = orchestrator._tutor_system_prompt(
        level="B1", name="Sam", goals=None, interests=None, memory_context=None
    )
    assert "Learner level: B1" in prompt
    assert "Speak like this" in prompt


def test_teachers_are_never_given_a_learner_voice():
    prompt = orchestrator._tutor_system_prompt(
        level="Advanced",
        name="Prof",
        goals=None,
        interests=None,
        memory_context=None,
        role="teacher",
    )
    assert "Speak like this" not in prompt
    assert "teaching assistant" in prompt
