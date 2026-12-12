"""Phase 1D: module practice grading uses the displayed publication."""

from __future__ import annotations

import json

import pytest

from app.db.session import SessionLocal
from app.models.content import ContentModule, ModuleQuestion
from app.models.user import User
from app.schemas.agent import AgentPayload, Question
from app.services import content_service, publishing_service, version_service

API = "/api/v1"
pytestmark = pytest.mark.anyio

ANSWER = "had finished"
EXPLANATION = "Past perfect precedes a past action."
QUESTION_TEXT = "I ___ my homework before dinner."


async def _signup_and_login(client, email: str) -> str:
    await client.post(
        f"{API}/auth/signup",
        json={
            "name": "module practice learner",
            "email": email,
            "password": "password123",
            "role": "learner",
        },
    )
    res = await client.post(
        f"{API}/auth/login",
        json={"email": email, "password": "password123"},
    )
    return res.json()["tokens"]["access_token"]


def _artifact(*, answer: str, question_text: str) -> dict:
    return {
        "type": "quiz",
        "title": "Module practice",
        "questions": [
            {
                "id": "1",
                "question": question_text,
                "options": [answer, "finished", "finish"],
                "answer": answer,
                "explanation": EXPLANATION,
            }
        ],
    }


def _seed_published_module() -> tuple[int, int, int]:
    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == "teacher@test.io").one()
        artifact = _artifact(answer=ANSWER, question_text=QUESTION_TEXT)
        payload = AgentPayload(
            title="Module practice",
            description="practice",
            text_response="body",
            questions=[
                Question(
                    id=1,
                    question=QUESTION_TEXT,
                    options=[ANSWER, "finished", "finish"],
                    answer=ANSWER,
                    explanation=EXPLANATION,
                    skill="Past Perfect",
                )
            ],
            artifact=artifact,
        )
        created = content_service.create_module(
            db,
            teacher_id=owner.id,
            prompt="phase1d module practice",
            module_type="quiz",
            level="Intermediate",
            payload=payload,
            confidence=0.9,
            status="pending",
            artifact=artifact,
        )
        module = publishing_service.publish(db, created.id, owner)
        question = (
            db.query(ModuleQuestion)
            .filter(ModuleQuestion.module_id == module.id)
            .one()
        )
        return module.id, question.id, module.published_version_id


async def _answer(client, question_id: int, version_id: int, selected: str, **extra):
    return await client.post(
        f"{API}/quiz/modules/{question_id}/answer",
        headers=extra.pop("headers", {}),
        json={"selected": selected, "published_version_id": version_id, **extra},
    )


async def test_module_practice_returns_no_answer_or_explanation(
    client, teacher_token
):
    _, question_id, version_id = _seed_published_module()
    learner_token = await _signup_and_login(client, "p1d-module-practice@test.io")
    h_learner = {"Authorization": f"Bearer {learner_token}"}

    wrong = await _answer(
        client,
        question_id,
        version_id,
        "finished",
        headers=h_learner,
        is_correct=True,
        score=99,
    )
    assert wrong.status_code == 200, wrong.text
    body = wrong.json()
    assert body["is_correct"] is False
    assert body["correct_answer"] == ""
    assert body["explanation"] is None
    assert body["mastery"]["skill"] == "Past Perfect"
    assert body["xp_awarded"] == 0
    assert ANSWER not in wrong.text
    assert EXPLANATION not in wrong.text

    right = await _answer(client, question_id, version_id, ANSWER, headers=h_learner)
    assert right.status_code == 200, right.text
    body = right.json()
    assert body["is_correct"] is True
    assert body["correct_answer"] == ""
    assert body["explanation"] is None
    assert body["mastery"]["skill"] == "Past Perfect"
    assert body["xp_awarded"] == 10
    assert ANSWER not in right.text
    assert EXPLANATION not in right.text


async def test_module_practice_requires_authentication(client, teacher_token):
    _, question_id, version_id = _seed_published_module()
    anonymous = await _answer(client, question_id, version_id, ANSWER)
    assert anonymous.status_code == 401


async def test_module_practice_grades_the_displayed_published_version(
    client, teacher_token
):
    module_id, question_id, version_v1 = _seed_published_module()
    learner_token = await _signup_and_login(client, "p1d-module-version@test.io")
    h_learner = {"Authorization": f"Bearer {learner_token}"}

    displayed = await client.get(f"{API}/content/{module_id}", headers=h_learner)
    assert displayed.status_code == 200, displayed.text
    assert displayed.json()["published_version_id"] == version_v1
    assert displayed.json()["questions"][0]["question"] == QUESTION_TEXT

    draft_artifact = _artifact(
        answer="draft answer", question_text="Draft question"
    )
    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == "teacher@test.io").one()
        draft = version_service.create_version(
            db,
            module_id,
            json.dumps(draft_artifact),
            description="draft v2",
            created_by=owner.id,
        )
        version_v2_draft = draft.id
        question = db.get(ModuleQuestion, question_id)
        question.question = "Draft question"
        question.options = json.dumps(["draft answer", "finished", "finish"])
        question.answer = "draft answer"
        question.explanation = "Draft explanation"
        db.commit()

    # The live question row now says "draft answer", but v1 grading must use the
    # v1 snapshot the learner actually retrieved.
    v1_grade = await _answer(client, question_id, version_v1, ANSWER, headers=h_learner)
    assert v1_grade.status_code == 200, v1_grade.text
    assert v1_grade.json()["is_correct"] is True
    assert v1_grade.json()["correct_answer"] == ""

    draft_key = await _answer(
        client, question_id, version_v2_draft, "draft answer", headers=h_learner
    )
    assert draft_key.status_code == 409
    assert draft_key.json() == {"detail": "Published version has changed"}

    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == "teacher@test.io").one()
        publishing_service.publish(db, module_id, owner)
        version_v2 = db.get(ContentModule, module_id).published_version_id
    assert version_v2 and version_v2 != version_v1

    stale = await _answer(client, question_id, version_v1, ANSWER, headers=h_learner)
    assert stale.status_code == 409
    assert stale.json() == {"detail": "Published version has changed"}

    current = await _answer(
        client, question_id, version_v2, "draft answer", headers=h_learner
    )
    assert current.status_code == 200, current.text
    assert current.json()["is_correct"] is True
    assert current.json()["correct_answer"] == ""


async def test_question_from_another_module_cannot_be_graded_with_wrong_version(
    client, teacher_token
):
    module_a, question_a, version_a = _seed_published_module()
    module_b, question_b, version_b = _seed_published_module()
    assert module_a != module_b
    assert question_a != question_b
    assert version_a != version_b

    learner_token = await _signup_and_login(client, "p1d-module-cross@test.io")
    h_learner = {"Authorization": f"Bearer {learner_token}"}

    mismatch = await _answer(client, question_b, version_a, ANSWER, headers=h_learner)
    assert mismatch.status_code == 409
    assert mismatch.json() == {"detail": "Published version has changed"}
    assert ANSWER not in mismatch.text

    valid = await _answer(client, question_b, version_b, ANSWER, headers=h_learner)
    assert valid.status_code == 200, valid.text
    assert valid.json()["is_correct"] is True
    assert valid.json()["correct_answer"] == ""
