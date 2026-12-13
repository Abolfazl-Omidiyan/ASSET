"""Phase 5 — classroom loop & analytics tests."""

from __future__ import annotations

import json

import pytest

from app.db.session import SessionLocal
from app.models.content import ContentModule, ModuleQuestion
from app.models.user import User
from app.services import publishing_service, version_service

API = "/api/v1"
pytestmark = pytest.mark.anyio


def _user(email: str) -> User:
    db = SessionLocal()
    try:
        return db.query(User).filter(User.email == email).one()
    finally:
        db.close()


def _seed_published_module(*, owner_email: str, n_questions: int = 2) -> int:
    db = SessionLocal()
    try:
        owner = db.query(User).filter(User.email == owner_email).one()
        artifact = {
            "type": "quiz",
            "title": "Travel Quiz",
            "questions": [
                {
                    "id": str(i + 1),
                    "question": f"Question {i + 1}?",
                    "options": [f"right{i}", f"wrong{i}"],
                    "answer": f"right{i}",
                    "explanation": "because",
                }
                for i in range(n_questions)
            ],
        }
        module = ContentModule(
            title="Travel Quiz",
            module_type="quiz",
            level="Beginner",
            body="Body",
            confidence=0.9,
            status="pending",
            artifact_json=json.dumps(artifact),
            created_by=owner.id,
        )
        db.add(module)
        db.flush()
        for i in range(n_questions):
            db.add(
                ModuleQuestion(
                    module_id=module.id,
                    position=i,
                    question=f"Question {i + 1}?",
                    options=json.dumps([f"right{i}", f"wrong{i}"]),
                    answer=f"right{i}",
                    explanation="because",
                    skill="Vocabulary",
                )
            )
        db.commit()
        version_service.create_version(
            db, module.id, module.artifact_json, created_by=owner.id
        )
        publishing_service.publish(db, module.id, owner)
        return module.id
    finally:
        db.close()


async def _new_teacher(client, email: str) -> dict:
    await client.post(
        f"{API}/auth/signup",
        json={"name": email, "email": email, "password": "password123", "role": "teacher"},
    )
    res = await client.post(f"{API}/auth/login", json={"email": email, "password": "password123"})
    return {"Authorization": f"Bearer {res.json()['tokens']['access_token']}"}


async def test_full_classroom_loop(client, teacher_token, learner_token):
    h_teacher = {"Authorization": f"Bearer {teacher_token}"}
    h_learner = {"Authorization": f"Bearer {learner_token}"}
    module_id = _seed_published_module(owner_email="teacher@test.io", n_questions=2)

    # create class
    created = await client.post(
        f"{API}/classes",
        json={"name": "English 101", "description": "Beginners"},
        headers=h_teacher,
    )
    assert created.status_code == 201, created.text
    classroom = created.json()
    assert len(classroom["join_code"]) == 6
    class_id = classroom["id"]

    # learner joins with the code
    joined = await client.post(
        f"{API}/classes/join", json={"join_code": classroom["join_code"]}, headers=h_learner
    )
    assert joined.status_code == 200
    assert joined.json()["learner_count"] == 1

    # joining twice is idempotent
    again = await client.post(
        f"{API}/classes/join", json={"join_code": classroom["join_code"]}, headers=h_learner
    )
    assert again.json()["learner_count"] == 1

    # bad code
    bad = await client.post(
        f"{API}/classes/join", json={"join_code": "ZZZZZZ"}, headers=h_learner
    )
    assert bad.status_code == 404

    # assign the published module
    assigned = await client.post(
        f"{API}/classes/{class_id}/assignments",
        json={"module_id": module_id},
        headers=h_teacher,
    )
    assert assigned.status_code == 201, assigned.text
    assert assigned.json()["module_title"] == "Travel Quiz"
    assert assigned.json()["question_count"] == 2

    # learner sees the assignment with no progress yet
    mine = await client.get(f"{API}/assignments/mine", headers=h_learner)
    assert mine.status_code == 200
    rows = mine.json()
    assert len(rows) == 1
    assert rows[0]["completed"] is False
    assert rows[0]["class_name"] == "English 101"

    # learner answers both questions correctly
    module = (await client.get(f"{API}/content/{module_id}", headers=h_teacher)).json()
    for q in module["questions"]:
        res = await client.post(
            f"{API}/quiz/modules/{q['id']}/answer",
            json={
                "selected": q["answer"],
                "published_version_id": module["published_version_id"],
            },
            headers=h_learner,
        )
        assert res.json()["is_correct"] is True

    mine = await client.get(f"{API}/assignments/mine", headers=h_learner)
    assert mine.json()[0]["completed"] is True
    assert mine.json()[0]["accuracy"] == 100

    # teacher analytics reflect the attempt
    analytics = await client.get(f"{API}/classes/{class_id}/analytics", headers=h_teacher)
    assert analytics.status_code == 200, analytics.text
    data = analytics.json()
    assert data["learner_count"] == 1
    assert data["assignment_count"] == 1
    assert data["total_attempts"] == 2
    assert data["avg_accuracy"] == 100
    assert data["completion_rate"] == 100
    assert data["skills"] and data["skills"][0]["skill"] == "Vocabulary"
    assert data["roster"][0]["accuracy"] == 100
    assert data["at_risk"] == []
    assert data["hardest_items"][0]["attempts"] == 1


async def test_assign_requires_published_module(client, teacher_token):
    h_teacher = {"Authorization": f"Bearer {teacher_token}"}
    classroom = (
        await client.post(f"{API}/classes", json={"name": "Drafts"}, headers=h_teacher)
    ).json()

    db = SessionLocal()
    try:
        owner = db.query(User).filter(User.email == "teacher@test.io").one()
        draft = ContentModule(
            title="Draft", module_type="quiz", level="Beginner", status="draft", created_by=owner.id
        )
        db.add(draft)
        db.commit()
        draft_id = draft.id
    finally:
        db.close()

    res = await client.post(
        f"{API}/classes/{classroom['id']}/assignments",
        json={"module_id": draft_id},
        headers=h_teacher,
    )
    assert res.status_code == 400


async def test_classroom_authorization(client, teacher_token, learner_token):
    h_teacher = {"Authorization": f"Bearer {teacher_token}"}
    h_learner = {"Authorization": f"Bearer {learner_token}"}
    classroom = (
        await client.post(f"{API}/classes", json={"name": "Private"}, headers=h_teacher)
    ).json()

    # learners cannot create classes
    assert (await client.post(f"{API}/classes", json={"name": "Nope"}, headers=h_learner)).status_code == 403

    # a different teacher cannot read another teacher's class/analytics
    other = await _new_teacher(client, "other_teacher@test.io")
    assert (await client.get(f"{API}/classes/{classroom['id']}", headers=other)).status_code == 403
    assert (
        await client.get(f"{API}/classes/{classroom['id']}/analytics", headers=other)
    ).status_code == 403

    # unauthenticated
    assert (await client.get(f"{API}/classes")).status_code == 401


async def test_analytics_flags_at_risk_learners(client, teacher_token):
    h_teacher = {"Authorization": f"Bearer {teacher_token}"}
    # A learner created only for this test: the shared class-wide fixture
    # learner accumulates mastery from every other test in the session, which
    # makes "weakest skill" assertions depend on cross-test state. A fresh
    # learner's attempts here are the only mastery rows, so the result does not
    # depend on DB row ordering (SQLite vs Postgres).
    await client.post(
        f"{API}/auth/signup",
        json={
            "name": "at-risk learner",
            "email": "at_risk_learner@test.io",
            "password": "password123",
            "role": "learner",
        },
    )
    learner_token = (
        await client.post(
            f"{API}/auth/login",
            json={"email": "at_risk_learner@test.io", "password": "password123"},
        )
    ).json()["tokens"]["access_token"]
    h_learner = {"Authorization": f"Bearer {learner_token}"}
    module_id = _seed_published_module(owner_email="teacher@test.io", n_questions=4)

    classroom = (
        await client.post(f"{API}/classes", json={"name": "Analytics"}, headers=h_teacher)
    ).json()
    await client.post(
        f"{API}/classes/join", json={"join_code": classroom["join_code"]}, headers=h_learner
    )
    await client.post(
        f"{API}/classes/{classroom['id']}/assignments",
        json={"module_id": module_id},
        headers=h_teacher,
    )

    module = (await client.get(f"{API}/content/{module_id}", headers=h_teacher)).json()
    for q in module["questions"]:
        wrong = next(o for o in q["options"] if o != q["answer"])
        await client.post(
            f"{API}/quiz/modules/{q['id']}/answer",
            json={
                "selected": wrong,
                "published_version_id": module["published_version_id"],
            },
            headers=h_learner,
        )

    data = (await client.get(f"{API}/classes/{classroom['id']}/analytics", headers=h_teacher)).json()
    assert data["avg_accuracy"] == 0
    assert len(data["at_risk"]) == 1
    assert data["at_risk"][0]["weakest_skill"] == "Vocabulary"
    assert data["completion_rate"] == 100
