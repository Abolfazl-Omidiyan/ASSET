"""Phase 1A security regressions: learner answer keys + teacher ownership."""

from __future__ import annotations

import json

import pytest

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.content import ContentModule
from app.models.user import User
from app.schemas.agent import AgentPayload, Question
from app.services import content_service, publishing_service, version_service

API = "/api/v1"
pytestmark = pytest.mark.anyio


async def _signup_and_login(client, email: str, role: str = "learner") -> str:
    await client.post(
        f"{API}/auth/signup",
        json={
            "name": f"{role} {email}",
            "email": email,
            "password": "password123",
            "role": role,
        },
    )
    res = await client.post(
        f"{API}/auth/login",
        json={"email": email, "password": "password123"},
    )
    return res.json()["tokens"]["access_token"]


def _seed_module(
    *,
    owner_email: str,
    module_type: str,
    artifact: dict,
    questions: list[Question] | None = None,
    status: str = "published",
    verification: dict | None = None,
) -> tuple[int, str | None]:
    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == owner_email).one()
        payload = AgentPayload(
            title=f"{module_type} security module",
            description="phase 1a",
            text_response="body",
            questions=questions or [],
            artifact=artifact,
        )
        created = content_service.create_module(
            db,
            teacher_id=owner.id,
            prompt=f"phase1a {module_type}",
            module_type=module_type,
            level="Intermediate",
            payload=payload,
            confidence=0.9,
            status=status,
            verification=verification,
            artifact=artifact,
        )
        module = db.get(ContentModule, created.id)
        token = None
        if status == "published":
            module = publishing_service.publish(db, module.id, owner)
            token = module.share_token
        return module.id, token


def _assert_quiz_artifact_is_safe(artifact: dict) -> None:
    assert artifact["questions"]
    for question in artifact["questions"]:
        assert "answer" not in question
        assert "correct_answer" not in question
        assert "explanation" not in question
        assert "scoring" not in question


def _assert_exam_artifact_is_safe(artifact: dict) -> None:
    assert artifact["sections"]
    for section in artifact["sections"]:
        for question in section["questions"]:
            assert "answer" not in question
            assert "explanation" not in question


def _assert_game_artifact_is_safe(artifact: dict) -> None:
    assert artifact["rounds"]
    for round_ in artifact["rounds"]:
        assert "answer" not in round_


async def test_learner_cannot_read_quiz_answer_keys(
    client, teacher_token, learner_token
):
    question = Question(
        id=1,
        question="Pick the correct option",
        options=["right", "wrong"],
        answer="right",
        explanation="because it is right",
        skill="Vocabulary",
    )
    artifact = {
        "type": "quiz",
        "title": "Secret quiz",
        "questions": [
            {
                "id": "1",
                "question": "Pick the correct option",
                "options": ["right", "wrong"],
                "answer": "right",
                "explanation": "because it is right",
                "skill": "Vocabulary",
            }
        ],
        "scoring": "one point each",
    }
    module_id, share = _seed_module(
        owner_email="teacher@test.io",
        module_type="quiz",
        artifact=artifact,
        questions=[question],
        verification={"status": "verified", "score": 0.9},
    )

    h_learner = {"Authorization": f"Bearer {learner_token}"}

    detail = await client.get(f"{API}/content/{module_id}", headers=h_learner)
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["questions"][0]["answer"] is None
    assert body["questions"][0]["explanation"] is None
    assert body["verification"] is None
    _assert_quiz_artifact_is_safe(body["artifact"])

    listing = await client.get(f"{API}/content", headers=h_learner)
    assert listing.status_code == 200
    row = next(m for m in listing.json() if m["id"] == module_id)
    _assert_quiz_artifact_is_safe(row["artifact"])

    public = await client.get(f"{API}/content/public/activities/{share}")
    assert public.status_code == 200, public.text
    _assert_quiz_artifact_is_safe(public.json()["artifact"])

    # The owning teacher legitimately sees the key.
    h_teacher = {"Authorization": f"Bearer {teacher_token}"}
    owner_view = await client.get(f"{API}/content/{module_id}", headers=h_teacher)
    assert owner_view.status_code == 200
    assert owner_view.json()["questions"][0]["answer"] == "right"
    assert owner_view.json()["artifact"]["questions"][0]["answer"] == "right"


async def test_learner_cannot_read_exam_answer_keys(
    client, teacher_token, learner_token
):
    artifact = {
        "type": "exam",
        "title": "Secret exam",
        "sections": [
            {
                "title": "Section A",
                "instructions": "Choose one",
                "questions": [
                    {
                        "id": "e1",
                        "question": "Exam question",
                        "options": ["right", "wrong"],
                        "answer": "right",
                        "explanation": "secret explanation",
                    }
                ],
            }
        ],
    }
    module_id, share = _seed_module(
        owner_email="teacher@test.io",
        module_type="exam",
        artifact=artifact,
    )

    h_learner = {"Authorization": f"Bearer {learner_token}"}
    detail = await client.get(f"{API}/content/{module_id}", headers=h_learner)
    assert detail.status_code == 200, detail.text
    _assert_exam_artifact_is_safe(detail.json()["artifact"])

    listing = await client.get(f"{API}/content", headers=h_learner)
    assert listing.status_code == 200
    row = next(m for m in listing.json() if m["id"] == module_id)
    _assert_exam_artifact_is_safe(row["artifact"])

    public = await client.get(f"{API}/content/public/activities/{share}")
    assert public.status_code == 200, public.text
    _assert_exam_artifact_is_safe(public.json()["artifact"])

    h_teacher = {"Authorization": f"Bearer {teacher_token}"}
    owner_view = await client.get(f"{API}/content/{module_id}", headers=h_teacher)
    assert owner_view.status_code == 200
    assert owner_view.json()["artifact"]["sections"][0]["questions"][0]["answer"] == "right"


async def test_learner_cannot_read_game_answers(client, teacher_token, learner_token):
    artifact = {
        "type": "game",
        "title": "Secret game",
        "rounds": [
            {"prompt": "Say the word", "answer": "secret", "hint": "starts with s"}
        ],
        "scoring": "points",
    }
    module_id, share = _seed_module(
        owner_email="teacher@test.io",
        module_type="game",
        artifact=artifact,
    )

    h_learner = {"Authorization": f"Bearer {learner_token}"}
    detail = await client.get(f"{API}/content/{module_id}", headers=h_learner)
    assert detail.status_code == 200, detail.text
    _assert_game_artifact_is_safe(detail.json()["artifact"])
    assert detail.json()["artifact"]["rounds"][0]["hint"] == "starts with s"

    listing = await client.get(f"{API}/content", headers=h_learner)
    assert listing.status_code == 200
    row = next(m for m in listing.json() if m["id"] == module_id)
    _assert_game_artifact_is_safe(row["artifact"])

    public = await client.get(f"{API}/content/public/activities/{share}")
    assert public.status_code == 200, public.text
    _assert_game_artifact_is_safe(public.json()["artifact"])

    h_teacher = {"Authorization": f"Bearer {teacher_token}"}
    owner_view = await client.get(f"{API}/content/{module_id}", headers=h_teacher)
    assert owner_view.status_code == 200
    assert owner_view.json()["artifact"]["rounds"][0]["answer"] == "secret"


async def test_server_side_grading_still_has_private_answer_key(
    client, teacher_token, learner_token
):
    artifact = {
        "type": "quiz",
        "title": "Graded quiz",
        "questions": [
            {
                "id": "1",
                "question": "Pick one",
                "options": ["right", "wrong"],
                "answer": "right",
                "explanation": "server-only",
            }
        ],
    }
    _, share = _seed_module(
        owner_email="teacher@test.io",
        module_type="quiz",
        artifact=artifact,
    )
    h_learner = {"Authorization": f"Bearer {learner_token}"}

    activity = await client.get(f"{API}/content/public/activities/{share}")
    started = await client.post(
        f"{API}/content/public/activities/{share}/attempts",
        headers=h_learner,
        json={"published_version_id": activity.json()["published_version_id"]},
    )
    assert started.status_code == 200, started.text
    attempt_id = started.json()["attempt_id"]

    submitted = await client.post(
        f"{API}/content/assessment-attempts/{attempt_id}/submit",
        headers=h_learner,
        json={"answers": [{"question_id": "1", "answer": "right"}]},
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["score"] == 1.0

    fetched = await client.get(
        f"{API}/content/assessment-attempts/{attempt_id}", headers=h_learner
    )
    assert fetched.status_code == 200
    assert fetched.json()["result"]["correct"] == 1


async def test_teacher_cannot_list_other_private_content(
    client, teacher_token, learner_token
):
    draft_id, _ = _seed_module(
        owner_email="teacher@test.io",
        module_type="flashcard",
        artifact={
            "type": "flashcard",
            "title": "Private draft",
            "cards": [{"front": "a", "back": "b"}],
        },
        status="draft",
    )
    other_token = await _signup_and_login(client, "phase1a-other@test.io", "teacher")
    h_other = {"Authorization": f"Bearer {other_token}"}
    h_learner = {"Authorization": f"Bearer {learner_token}"}

    other_listing = await client.get(f"{API}/content", headers=h_other)
    assert other_listing.status_code == 200
    assert all(m["id"] != draft_id for m in other_listing.json())

    learner_listing = await client.get(f"{API}/content", headers=h_learner)
    assert learner_listing.status_code == 200
    assert all(m["id"] != draft_id for m in learner_listing.json())

    owner_listing = await client.get(
        f"{API}/content", headers={"Authorization": f"Bearer {teacher_token}"}
    )
    assert any(m["id"] == draft_id for m in owner_listing.json())


async def test_teacher_cannot_get_other_private_content_by_id(
    client, teacher_token
):
    draft_id, _ = _seed_module(
        owner_email="teacher@test.io",
        module_type="quiz",
        artifact={
            "type": "quiz",
            "title": "Private quiz",
            "questions": [
                {
                    "id": "1",
                    "question": "q",
                    "options": ["a", "b"],
                    "answer": "a",
                    "explanation": "secret",
                }
            ],
        },
        questions=[
            Question(
                id=1,
                question="q",
                options=["a", "b"],
                answer="a",
                explanation="secret",
            )
        ],
        status="draft",
    )
    other_token = await _signup_and_login(client, "phase1a-other-get@test.io", "teacher")
    h_other = {"Authorization": f"Bearer {other_token}"}

    denied = await client.get(f"{API}/content/{draft_id}", headers=h_other)
    assert denied.status_code == 404

    owner_view = await client.get(
        f"{API}/content/{draft_id}",
        headers={"Authorization": f"Bearer {teacher_token}"},
    )
    assert owner_view.status_code == 200
    assert owner_view.json()["questions"][0]["answer"] == "a"


async def test_teacher_cannot_read_other_published_answer_keys(client, teacher_token):
    artifact = {
        "type": "quiz",
        "title": "Other teacher published quiz",
        "questions": [
            {
                "id": "1",
                "question": "q",
                "options": ["right", "wrong"],
                "answer": "right",
                "explanation": "secret",
            }
        ],
    }
    module_id, _ = _seed_module(
        owner_email="teacher@test.io",
        module_type="quiz",
        artifact=artifact,
        questions=[
            Question(
                id=1,
                question="q",
                options=["right", "wrong"],
                answer="right",
                explanation="secret",
            )
        ],
    )
    other_token = await _signup_and_login(
        client, "phase1a-other-published@test.io", "teacher"
    )
    h_other = {"Authorization": f"Bearer {other_token}"}

    detail = await client.get(f"{API}/content/{module_id}", headers=h_other)
    assert detail.status_code == 200, detail.text
    assert detail.json()["questions"][0]["answer"] is None
    assert detail.json()["questions"][0]["explanation"] is None
    assert detail.json()["verification"] is None
    _assert_quiz_artifact_is_safe(detail.json()["artifact"])

    listing = await client.get(f"{API}/content", headers=h_other)
    assert listing.status_code == 200
    row = next(m for m in listing.json() if m["id"] == module_id)
    _assert_quiz_artifact_is_safe(row["artifact"])


async def test_teacher_cannot_edit_restore_or_publish_other_content(
    client, teacher_token
):
    draft_id, _ = _seed_module(
        owner_email="teacher@test.io",
        module_type="flashcard",
        artifact={
            "type": "flashcard",
            "title": "Owner draft",
            "cards": [{"front": "a", "back": "b"}],
        },
        status="draft",
    )
    other_token = await _signup_and_login(client, "phase1a-other-write@test.io", "teacher")
    h_other = {"Authorization": f"Bearer {other_token}"}

    preview = await client.post(
        f"{API}/content/{draft_id}/edit/preview",
        headers=h_other,
        json={"instruction": "change this content"},
    )
    assert preview.status_code in (403, 404)

    apply = await client.post(
        f"{API}/content/{draft_id}/edit/apply",
        headers=h_other,
        json={
            "instruction": "change this content",
            "artifact": {
                "type": "flashcard",
                "title": "Hijacked",
                "cards": [{"front": "x", "back": "y"}],
            },
        },
    )
    assert apply.status_code in (403, 404)

    versions = await client.get(f"{API}/content/{draft_id}/versions", headers=h_other)
    assert versions.status_code == 404

    restore = await client.post(
        f"{API}/content/{draft_id}/versions/1/restore", headers=h_other
    )
    assert restore.status_code == 404

    publish = await client.post(f"{API}/content/{draft_id}/publish", headers=h_other)
    assert publish.status_code in (400, 403, 404)

    unpublish = await client.post(f"{API}/content/{draft_id}/unpublish", headers=h_other)
    assert unpublish.status_code in (400, 403, 404)

    share = await client.get(f"{API}/content/{draft_id}/share", headers=h_other)
    assert share.status_code == 404

    status_change = await client.post(
        f"{API}/content/{draft_id}/status", headers=h_other, json={"status": "published"}
    )
    assert status_change.status_code in (400, 403, 404)

    with SessionLocal() as db:
        module = db.get(ContentModule, draft_id)
        assert module is not None
        assert module.status == "draft"
        assert json.loads(module.artifact_json)["title"] == "Owner draft"


async def test_admin_retains_private_content_access(client, teacher_token, monkeypatch):
    draft_id, _ = _seed_module(
        owner_email="teacher@test.io",
        module_type="quiz",
        artifact={
            "type": "quiz",
            "title": "Admin-visible draft",
            "questions": [
                {
                    "id": "1",
                    "question": "q",
                    "options": ["a", "b"],
                    "answer": "a",
                    "explanation": "secret",
                }
            ],
        },
        questions=[
            Question(
                id=1,
                question="q",
                options=["a", "b"],
                answer="a",
                explanation="secret",
            )
        ],
        status="draft",
    )
    admin_email = "phase1a-admin@example.com"
    monkeypatch.setattr(settings, "admin_emails", [admin_email])
    admin_token = await _signup_and_login(client, admin_email, "teacher")
    h_admin = {"Authorization": f"Bearer {admin_token}"}

    detail = await client.get(f"{API}/content/{draft_id}", headers=h_admin)
    assert detail.status_code == 200, detail.text
    assert detail.json()["questions"][0]["answer"] == "a"
    assert detail.json()["artifact"]["questions"][0]["answer"] == "a"

    listing = await client.get(f"{API}/content", headers=h_admin)
    assert listing.status_code == 200
    row = next(m for m in listing.json() if m["id"] == draft_id)
    assert row["questions"][0]["answer"] == "a"


async def test_assessment_attempt_remains_pinned_to_published_version(
    client, teacher_token, learner_token
):
    artifact_v1 = {
        "type": "quiz",
        "title": "Versioned quiz",
        "questions": [
            {
                "id": "1",
                "question": "v1 question",
                "options": ["a", "b"],
                "answer": "a",
            }
        ],
    }
    module_id, share = _seed_module(
        owner_email="teacher@test.io",
        module_type="quiz",
        artifact=artifact_v1,
    )
    with SessionLocal() as db:
        v1 = db.get(ContentModule, module_id).published_version_id

    h_learner = {"Authorization": f"Bearer {learner_token}"}
    started = await client.post(
        f"{API}/content/public/activities/{share}/attempts",
        headers=h_learner,
        json={"published_version_id": v1},
    )
    assert started.status_code == 200, started.text
    assert started.json()["published_version_id"] == v1
    attempt_id = started.json()["attempt_id"]

    # Republish a v2 with a different key after the attempt started.
    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == "teacher@test.io").one()
        version_service.create_version(
            db,
            module_id,
            json.dumps(
                {
                    "type": "quiz",
                    "title": "Versioned quiz",
                    "questions": [
                        {
                            "id": "1",
                            "question": "v2 question",
                            "options": ["a", "b"],
                            "answer": "b",
                        }
                    ],
                }
            ),
            description="v2",
            created_by=owner.id,
        )
        publishing_service.publish(db, module_id, owner)

    submitted = await client.post(
        f"{API}/content/assessment-attempts/{attempt_id}/submit",
        headers=h_learner,
        json={"answers": [{"question_id": "1", "answer": "a"}]},
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["score"] == 1.0
