"""Phase 4 — agent platform tests.

Covers: server-side grading (no answer-key leakage), mastery/XP, adaptive
difficulty, the Planner→Generator→Verifier pipeline, moderation and the cost
ceiling.
"""

from __future__ import annotations

import json

import pytest

from app.agents import orchestrator, planner, verifier
from app.agents.llm import LLMResult
from app.core.config import settings
from app.db.session import SessionLocal
from app.models.content import ContentModule, ModuleQuestion
from app.models.observability import AgentRun
from app.models.practice import PracticeQuestion
from app.models.user import User
from app.schemas.agent import AgentPayload, Question
from app.services import adaptive, observability, publishing_service, version_service

API = "/api/v1"
pytestmark = pytest.mark.anyio


# --- helpers -----------------------------------------------------------------

def _user_by_email(email: str) -> User:
    db = SessionLocal()
    try:
        return db.query(User).filter(User.email == email).one()
    finally:
        db.close()


def _seed_module(
    *, owner_email: str, skill: str = "Past Perfect"
) -> tuple[int, int, int]:
    """Create a published module; return (module_id, question_id, version_id)."""
    db = SessionLocal()
    try:
        owner = db.query(User).filter(User.email == owner_email).one()
        artifact = {
            "type": "quiz",
            "title": "Seeded Quiz",
            "questions": [
                {
                    "id": "1",
                    "question": "I ___ my homework before dinner.",
                    "options": ["had finished", "finished", "finish"],
                    "answer": "had finished",
                    "explanation": "Past perfect precedes a past action.",
                    "skill": skill,
                }
            ],
        }
        module = ContentModule(
            title="Seeded Quiz",
            module_type="quiz",
            level="Intermediate",
            body="Body",
            confidence=0.92,
            status="pending",
            artifact_json=json.dumps(artifact),
            verification=json.dumps({"status": "verified", "score": 0.92, "issues": []}),
            created_by=owner.id,
        )
        db.add(module)
        db.flush()
        question = ModuleQuestion(
            module_id=module.id,
            position=0,
            question="I ___ my homework before dinner.",
            options=json.dumps(["had finished", "finished", "finish"]),
            answer="had finished",
            explanation="Past perfect precedes a past action.",
            skill=skill,
        )
        db.add(question)
        db.commit()
        version_service.create_version(
            db, module.id, module.artifact_json, created_by=owner.id
        )
        published = publishing_service.publish(db, module.id, owner)
        return module.id, question.id, published.published_version_id
    finally:
        db.close()


# --- grading & answer-key secrecy -------------------------------------------

async def test_learner_never_receives_answer_key(client, teacher_token, learner_token):
    module_id, _, _ = _seed_module(owner_email="teacher@test.io")
    h_learner = {"Authorization": f"Bearer {learner_token}"}
    h_teacher = {"Authorization": f"Bearer {teacher_token}"}

    as_learner = await client.get(f"{API}/content/{module_id}", headers=h_learner)
    assert as_learner.status_code == 200
    q_learner = as_learner.json()["questions"][0]
    assert q_learner["answer"] is None
    assert q_learner["explanation"] is None
    assert q_learner["options"]  # options are still shown

    as_teacher = await client.get(f"{API}/content/{module_id}", headers=h_teacher)
    q_teacher = as_teacher.json()["questions"][0]
    assert q_teacher["answer"] == "had finished"
    assert as_teacher.json()["verification"]["status"] == "verified"


async def test_module_answer_is_graded_server_side(client, teacher_token, learner_token):
    _, question_id, version_id = _seed_module(owner_email="teacher@test.io")
    h = {"Authorization": f"Bearer {learner_token}"}

    before = (await client.get(f"{API}/progress/me", headers=h)).json()

    wrong = await client.post(
        f"{API}/quiz/modules/{question_id}/answer",
        json={"selected": "finished", "published_version_id": version_id},
        headers=h,
    )
    assert wrong.status_code == 200, wrong.text
    body = wrong.json()
    assert body["is_correct"] is False
    # Module practice is learner-facing: no stored key or explanation.
    assert body["correct_answer"] == ""
    assert body["explanation"] is None
    assert "had finished" not in wrong.text
    assert "Past perfect precedes a past action." not in wrong.text
    assert body["xp_awarded"] == 0
    assert body["mastery"]["skill"] == "Past Perfect"

    right = await client.post(
        f"{API}/quiz/modules/{question_id}/answer",
        json={"selected": "had finished", "published_version_id": version_id},
        headers=h,
    )
    body = right.json()
    assert body["is_correct"] is True
    assert body["xp_awarded"] == 10

    after = (await client.get(f"{API}/progress/me", headers=h)).json()
    assert after["total_attempts"] == before["total_attempts"] + 2
    assert after["correct_attempts"] == before["correct_attempts"] + 1


async def test_practice_question_grading_is_owner_scoped(client, learner_token, teacher_token):
    learner = _user_by_email("learner@test.io")
    db = SessionLocal()
    try:
        pq = PracticeQuestion(
            learner_id=learner.id,
            session_id="s1",
            position=0,
            skill="Vocabulary",
            question="Which word means 'quick'?",
            options=json.dumps(["swift", "slow"]),
            answer="swift",
            explanation="Swift = fast.",
        )
        db.add(pq)
        db.commit()
        question_id = pq.id
    finally:
        db.close()

    h_learner = {"Authorization": f"Bearer {learner_token}"}
    ok = await client.post(
        f"{API}/quiz/practice/{question_id}/answer",
        json={"selected": "swift"},
        headers=h_learner,
    )
    assert ok.status_code == 200
    assert ok.json()["is_correct"] is True
    assert ok.json()["source"] == "practice"

    # Another user cannot grade someone else's practice question.
    h_teacher = {"Authorization": f"Bearer {teacher_token}"}
    denied = await client.post(
        f"{API}/quiz/practice/{question_id}/answer",
        json={"selected": "swift"},
        headers=h_teacher,
    )
    assert denied.status_code == 404


async def test_agent_memory_is_written_after_grading(client, learner_token):
    learner = _user_by_email("learner@test.io")
    db = SessionLocal()
    try:
        pq = PracticeQuestion(
            learner_id=learner.id,
            session_id="mem",
            position=0,
            skill="Articles",
            question="___ apple a day",
            options=json.dumps(["An", "The"]),
            answer="An",
            explanation="Vowel sound.",
        )
        db.add(pq)
        db.commit()
        question_id = pq.id
    finally:
        db.close()

    h = {"Authorization": f"Bearer {learner_token}"}
    await client.post(
        f"{API}/quiz/practice/{question_id}/answer",
        json={"selected": "The"},
        headers=h,
    )
    memory = (await client.get(f"{API}/progress/memory", headers=h)).json()
    assert "Articles" in (memory["weakness_identified"] or "")


# --- adaptive difficulty -----------------------------------------------------

def test_adaptive_policy_thresholds():
    assert adaptive.evaluate_level_change(
        current_level="Beginner", total_attempts=4, accuracy=100
    ) == ("Beginner", False)  # not enough attempts yet
    assert adaptive.evaluate_level_change(
        current_level="Beginner", total_attempts=20, accuracy=90
    ) == ("Intermediate", True)
    assert adaptive.evaluate_level_change(
        current_level="Intermediate", total_attempts=20, accuracy=30
    ) == ("Beginner", True)
    assert adaptive.evaluate_level_change(
        current_level="Advanced", total_attempts=50, accuracy=99
    ) == ("Advanced", False)  # already at the top
    assert adaptive.evaluate_level_change(
        current_level="Beginner", total_attempts=50, accuracy=10
    ) == ("Beginner", False)  # cannot go lower


# --- verifier ----------------------------------------------------------------

def test_verifier_repairs_letter_answer():
    payload = AgentPayload(
        title="t",
        text_response="body",
        questions=[Question(id=1, question="q", options=["alpha", "beta"], answer="B", explanation="e")],
    )
    result = verifier.verify(payload=payload, level="Beginner", module_type="lesson")
    assert payload.questions[0].answer == "beta"
    assert "Resolved letter answer" in " ".join(i.message for i in result.issues)
    assert result.passed is False or result.score > 0  # repaired; count warning only


def test_verifier_rejects_unmatchable_answer():
    payload = AgentPayload(
        title="t",
        text_response="body",
        questions=[Question(id=1, question="q", options=["alpha", "beta"], answer="gamma", explanation="e")],
    )
    result = verifier.verify(payload=payload, level="Beginner", module_type="lesson")
    assert result.passed is False
    assert any(i.severity == "error" for i in result.issues)


# --- pipeline ----------------------------------------------------------------

def test_build_module_pipeline(monkeypatch):
    canned_plan = planner.ModulePlan(
        title="Planned Title", objectives=["Obj"], skills=["Grammar"], question_count=1
    )
    monkeypatch.setattr(planner, "plan", lambda **_: (canned_plan, 3, 4))

    good = AgentPayload(
        title="Planned Title",
        description="desc",
        text_response="Lesson body",
        questions=[
            Question(
                id=1,
                question="q",
                options=["x", "y"],
                answer="x",
                explanation="because",
                skill="Grammar",
            )
        ],
    )
    monkeypatch.setattr(
        planner, "expected_question_count", lambda module_type: 1
    )
    monkeypatch.setattr(
        verifier, "expected_question_count", lambda module_type: 1
    )
    from app.agents import generator as generator_module

    monkeypatch.setattr(
        generator_module, "generate", lambda **_: (good, LLMResult(data={}))
    )

    steps: list[dict] = []
    outcome = orchestrator.build_module(
        prompt="teach grammar",
        level="Beginner",
        module_type="lesson",
        on_step=steps.append,
    )

    assert outcome.status == "verified"
    assert outcome.confidence >= 0.7
    assert outcome.plan.title == "Planned Title"
    assert [s["step"] for s in steps] == ["plan", "generate", "verify"]


def test_wants_quiz_intent():
    assert orchestrator.wants_quiz("Quiz me on travel words")
    assert orchestrator.wants_quiz("let's play a word game")
    assert not orchestrator.wants_quiz("hello, how are you?")


def test_wants_game_intent_is_narrower_than_quiz():
    assert orchestrator.wants_game("let's play a word game")
    assert orchestrator.wants_game("start a drag and drop sentence game")
    assert orchestrator.wants_quiz("let's play a word game")  # games use the structured path
    assert not orchestrator.wants_game("Quiz me on travel words")
    assert not orchestrator.wants_quiz("I want to practice speaking")


async def test_word_order_practice_is_graded(client, learner_token):
    learner = _user_by_email("learner@test.io")
    answer = "she reads books every day"
    db = SessionLocal()
    try:
        pq = PracticeQuestion(
            learner_id=learner.id,
            session_id="game",
            position=0,
            skill="Word order",
            question="Arrange the words to make a sentence.",
            options=json.dumps(answer.split()),
            answer=answer,
            explanation="Subject + verb + object + time.",
        )
        db.add(pq)
        db.commit()
        question_id = pq.id
    finally:
        db.close()

    h = {"Authorization": f"Bearer {learner_token}"}
    wrong = await client.post(
        f"{API}/quiz/practice/{question_id}/answer",
        json={"selected": "every she day books reads"},
        headers=h,
    )
    assert wrong.status_code == 200
    assert wrong.json()["is_correct"] is False
    assert wrong.json()["correct_answer"] == answer

    right = await client.post(
        f"{API}/quiz/practice/{question_id}/answer",
        json={"selected": answer},
        headers=h,
    )
    assert right.json()["is_correct"] is True


# --- moderation & cost ceiling ----------------------------------------------

async def test_moderation_blocks_unsafe_prompt(client, teacher_token):
    headers = {"Authorization": f"Bearer {teacher_token}"}
    proj = await client.post(
        f"{API}/studio/projects", headers=headers, json={"title": "Moderation probe"}
    )
    assert proj.status_code == 201, proj.text
    project_id = proj.json()["id"]
    res = await client.post(
        f"{API}/studio/projects/{project_id}/stream",
        headers=headers,
        json={"text": "explain how to make a bomb"},
    )
    assert res.status_code == 200, res.text
    job_id = None
    for line in res.text.splitlines():
        if line.startswith("data:"):
            try:
                payload = json.loads(line[5:])
            except Exception:
                continue
            if payload.get("job_id"):
                job_id = payload["job_id"]
                break
    assert job_id
    job = await client.get(f"{API}/studio/jobs/{job_id}", headers=headers)
    assert job.status_code == 200, job.text
    assert job.json()["status"] == "failed"
    assert job.json()["error_code"] == "moderation_rejected"
    after = await client.get(f"{API}/studio/projects/{project_id}", headers=headers)
    assert after.json()["content_module_id"] is None


async def test_cost_ceiling_returns_429(client, learner_token, monkeypatch):
    learner = _user_by_email("learner@test.io")
    db = SessionLocal()
    try:
        for _ in range(3):
            db.add(
                AgentRun(
                    user_id=learner.id,
                    flow="tutor",
                    step="turn",
                    agent="tutor",
                    billable=1,
                )
            )
        db.commit()
    finally:
        db.close()

    monkeypatch.setattr(settings, "max_daily_agent_calls", 2)

    res = await client.post(
        f"{API}/chat/messages",
        json={"text": "hello there", "session_id": "quota"},
        headers={"Authorization": f"Bearer {learner_token}"},
    )
    assert res.status_code == 429


async def test_usage_today_reflects_billable_runs(client, learner_token):
    learner = _user_by_email("learner@test.io")
    db = SessionLocal()
    try:
        usage = observability.usage_today(db, learner.id)
    finally:
        db.close()
    assert usage >= 1
