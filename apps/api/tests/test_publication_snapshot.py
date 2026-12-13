"""Phase 1D: immutable publication snapshots and snapshot-only retrieval."""

from __future__ import annotations

import json

import pytest

from app.db.session import SessionLocal
from app.models.content import ContentModule, ModuleQuestion
from app.models.content_version import ContentModuleVersion
from app.models.user import User
from app.schemas.agent import AgentPayload, Question
from app.schemas.publication import PublishedModuleSnapshot
from app.services import content_service, publishing_service, version_service

API = "/api/v1"
pytestmark = pytest.mark.anyio


def _quiz_artifact(answer: str = "a", title: str = "Snapshot quiz") -> dict:
    return {
        "type": "quiz",
        "title": title,
        "questions": [
            {
                "id": "1",
                "question": "q1",
                "options": ["a", "b"],
                "answer": answer,
                "explanation": "server explanation",
            }
        ],
    }


def _seed_module(
    *,
    owner_email: str = "teacher@test.io",
    title: str = "Snapshot module",
    body: str = "Published body",
    summary: str = "Published summary",
    artifact: dict | None = None,
    questions: list[Question] | None = None,
) -> int:
    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == owner_email).one()
        payload = AgentPayload(
            title=title,
            description=summary,
            text_response=body,
            questions=questions or [],
            artifact=artifact or _quiz_artifact(),
        )
        created = content_service.create_module(
            db,
            teacher_id=owner.id,
            prompt="phase1d",
            module_type="quiz",
            level="Intermediate",
            payload=payload,
            confidence=0.83,
            status="pending",
            artifact=payload.artifact,
        )
        return created.id


def _publish(module_id: int) -> int:
    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == "teacher@test.io").one()
        module = publishing_service.publish(db, module_id, owner)
        assert module.published_version_id is not None
        return module.published_version_id


def _version(version_id: int) -> ContentModuleVersion:
    with SessionLocal() as db:
        return db.get(ContentModuleVersion, version_id)


async def test_publish_writes_complete_snapshot(client, teacher_token):
    question = Question(
        id=1,
        question="Capital of France?",
        options=["Paris", "Rome"],
        answer="Paris",
        explanation="Paris is the capital.",
        skill="Geography",
    )
    module_id = _seed_module(
        title="Complete snapshot",
        body="Read this first.",
        summary="A geography check",
        artifact=_quiz_artifact(answer="Paris"),
        questions=[question],
    )
    version_id = _publish(module_id)

    with SessionLocal() as db:
        module = db.get(ContentModule, module_id)
        version = db.get(ContentModuleVersion, version_id)
        assert module.published_version_id == version_id
        assert module.status == "published"
        assert version.module_id == module_id
        assert version.artifact_json == module.artifact_json

        raw = json.loads(version.snapshot_json)
        assert "artifact" not in raw
        snapshot = PublishedModuleSnapshot.model_validate(raw)

    assert snapshot.schema_version == 1
    assert snapshot.module_id == module_id
    assert snapshot.title == "Complete snapshot"
    assert snapshot.module_type == "quiz"
    assert snapshot.level == "Intermediate"
    assert snapshot.topic == "A geography check"
    assert snapshot.body == "Read this first."
    assert snapshot.summary == "A geography check"
    assert snapshot.confidence == 0.83
    assert snapshot.questions[0].question == "Capital of France?"
    assert snapshot.questions[0].options == ["Paris", "Rome"]
    assert snapshot.questions[0].answer == "Paris"
    assert snapshot.questions[0].explanation == "Paris is the capital."
    assert snapshot.questions[0].skill == "Geography"


async def test_invalid_current_version_prevents_publication(client, teacher_token):
    module_id = _seed_module()
    with SessionLocal() as db:
        module = db.get(ContentModule, module_id)
        module.current_version_id = None
        db.commit()

    with pytest.raises(ValueError, match="no current version"):
        _publish(module_id)

    with SessionLocal() as db:
        module = db.get(ContentModule, module_id)
        assert module.status == "pending"
        assert module.published_version_id is None
        assert module.share_token is None


async def test_foreign_current_version_prevents_publication(client, teacher_token):
    module_id = _seed_module()
    other_id = _seed_module(title="Other module")
    _publish(other_id)
    with SessionLocal() as db:
        other = db.get(ContentModule, other_id)
        module = db.get(ContentModule, module_id)
        module.current_version_id = other.published_version_id
        db.commit()

    with pytest.raises(ValueError, match="Invalid version reference"):
        _publish(module_id)

    with SessionLocal() as db:
        module = db.get(ContentModule, module_id)
        assert module.status == "pending"
        assert module.published_version_id is None


async def test_publication_cas_rejects_concurrent_draft_edit(client, teacher_token):
    module_id = _seed_module()
    with SessionLocal() as db:
        version_v1 = db.get(ContentModule, module_id).current_version_id
    assert version_v1

    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == "teacher@test.io").one()
        version_v2 = version_service.create_version(
            db,
            module_id,
            json.dumps(_quiz_artifact(answer="v2")),
            description="concurrent draft",
            created_by=owner.id,
        )
        assert version_v2.id != version_v1

    with SessionLocal() as db:
        version = db.get(ContentModuleVersion, version_v1)
        version.snapshot_json = '{"schema_version":1}'
        claimed = publishing_service._claim_publication(
            db,
            module_id=module_id,
            version_id=version_v1,
            share_token="cas-token",
        )
        assert claimed is False
        db.rollback()

    with SessionLocal() as db:
        module = db.get(ContentModule, module_id)
        assert module.published_version_id is None
        assert module.status == "pending"
        assert db.get(ContentModuleVersion, version_v1).snapshot_json is None


async def test_failed_snapshot_validation_preserves_previous_publication(
    client, teacher_token
):
    module_id = _seed_module()
    version_v1 = _publish(module_id)
    with SessionLocal() as db:
        snapshot_v1 = db.get(ContentModuleVersion, version_v1).snapshot_json
        owner = db.query(User).filter(User.email == "teacher@test.io").one()
        broken = version_service.create_version(
            db, module_id, "not-json", description="broken v2", created_by=owner.id
        )
        broken_id = broken.id

    with pytest.raises(ValueError, match="Published artifact is invalid"):
        _publish(module_id)

    with SessionLocal() as db:
        module = db.get(ContentModule, module_id)
        assert module.status == "published"
        assert module.published_version_id == version_v1
        assert db.get(ContentModuleVersion, version_v1).snapshot_json == snapshot_v1
        assert db.get(ContentModuleVersion, broken_id).snapshot_json is None

    public = await client.get(
        f"{API}/content/public/activities/{db_token(module_id)}"
    )
    assert public.status_code == 200, public.text
    assert public.json()["published_version_id"] == version_v1


def db_token(module_id: int) -> str:
    with SessionLocal() as db:
        return db.get(ContentModule, module_id).share_token


async def test_learner_retrieval_uses_snapshot_not_draft(
    client, teacher_token, learner_token
):
    module_id = _seed_module(
        questions=[
            Question(
                id=1,
                question="q1",
                options=["a", "b"],
                answer="a",
                explanation="server explanation",
                skill="General",
            )
        ]
    )
    version_v1 = _publish(module_id)
    token = db_token(module_id)

    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == "teacher@test.io").one()
        module = db.get(ContentModule, module_id)
        module.title = "Draft title"
        module.body = "Draft body with draft-secret"
        module.summary = "Draft summary"
        question = db.query(ModuleQuestion).filter(ModuleQuestion.module_id == module_id).one()
        question.question = "Draft question"
        question.answer = "draft-secret"
        db.commit()
        version_service.create_version(
            db,
            module_id,
            json.dumps(_quiz_artifact(answer="draft-answer", title="Draft artifact")),
            description="draft v2",
            created_by=owner.id,
        )

    public = await client.get(f"{API}/content/public/activities/{token}")
    assert public.status_code == 200, public.text
    public_body = public.json()
    assert public_body["title"] == "Snapshot module"
    assert public_body["body"] == "Published body"
    assert public_body["summary"] == "Published summary"
    assert public_body["published_version_id"] == version_v1
    assert "draft-secret" not in public.text

    h_learner = {"Authorization": f"Bearer {learner_token}"}
    learner = await client.get(f"{API}/content/{module_id}", headers=h_learner)
    assert learner.status_code == 200, learner.text
    learner_body = learner.json()
    assert learner_body["title"] == public_body["title"]
    assert learner_body["body"] == public_body["body"]
    assert learner_body["summary"] == public_body["summary"]
    assert learner_body["artifact"] == public_body["artifact"]
    assert learner_body["published_version_id"] == version_v1
    assert learner_body["questions"][0]["question"] == "q1"
    assert learner_body["questions"][0]["answer"] is None
    assert "draft-secret" not in learner.text

    h_teacher = {"Authorization": f"Bearer {teacher_token}"}
    owner_view = await client.get(f"{API}/content/{module_id}", headers=h_teacher)
    assert owner_view.status_code == 200, owner_view.text
    assert owner_view.json()["title"] == "Draft title"
    assert owner_view.json()["body"] == "Draft body with draft-secret"
    assert owner_view.json()["questions"][0]["question"] == "Draft question"
    assert owner_view.json()["questions"][0]["answer"] == "draft-secret"
    assert owner_view.json()["artifact"]["title"] == "Draft artifact"


async def test_missing_snapshot_is_unavailable_not_working_artifact(
    client, teacher_token, learner_token
):
    module_id = _seed_module()
    version_id = _publish(module_id)
    token = db_token(module_id)
    with SessionLocal() as db:
        version = db.get(ContentModuleVersion, version_id)
        version.snapshot_json = None
        module = db.get(ContentModule, module_id)
        module.artifact_json = json.dumps(
            {"type": "quiz", "title": "Working secret", "questions": [{"id": "1", "question": "draft-secret", "answer": "draft-secret"}]}
        )
        db.commit()

    public = await client.get(f"{API}/content/public/activities/{token}")
    assert public.status_code == 404
    assert "draft-secret" not in public.text

    h_learner = {"Authorization": f"Bearer {learner_token}"}
    learner = await client.get(f"{API}/content/{module_id}", headers=h_learner)
    assert learner.status_code == 404
    assert "draft-secret" not in learner.text

    listing = await client.get(f"{API}/content", headers=h_learner)
    assert listing.status_code == 200
    assert all(row["id"] != module_id for row in listing.json())

    h_teacher = {"Authorization": f"Bearer {teacher_token}"}
    owner_view = await client.get(f"{API}/content/{module_id}", headers=h_teacher)
    assert owner_view.status_code == 200
    assert owner_view.json()["artifact"]["title"] == "Working secret"


async def test_dangling_or_foreign_published_pointer_never_exposes_draft(
    client, teacher_token, learner_token
):
    module_id = _seed_module()
    other_id = _seed_module(title="Other")
    version_v1 = _publish(module_id)
    other_version = _publish(other_id)
    token = db_token(module_id)
    with SessionLocal() as db:
        module = db.get(ContentModule, module_id)
        module.artifact_json = json.dumps(
            {"type": "quiz", "title": "Draft secret", "questions": [{"id": "1", "question": "draft-secret", "answer": "draft-secret"}]}
        )
        db.commit()

    # A foreign-but-existing version is a valid relational state; the service
    # must still reject it because it does not belong to this module.
    with SessionLocal() as db:
        module = db.get(ContentModule, module_id)
        module.published_version_id = other_version
        db.commit()

    public = await client.get(f"{API}/content/public/activities/{token}")
    assert public.status_code == 404
    assert "draft-secret" not in public.text

    h_learner = {"Authorization": f"Bearer {learner_token}"}
    learner = await client.get(f"{API}/content/{module_id}", headers=h_learner)
    assert learner.status_code == 404
    assert "draft-secret" not in learner.text

    # A dangling pointer cannot be persisted on PostgreSQL because the FK
    # correctly rejects it. Exercise the same projection boundary with an
    # uncommitted in-memory value instead.
    with SessionLocal() as db:
        module = db.get(ContentModule, module_id)
        module.published_version_id = 999_999
        assert content_service._published_content(db, module) is None
        db.rollback()

    with SessionLocal() as db:
        module = db.get(ContentModule, module_id)
        module.published_version_id = version_v1
        db.commit()


async def test_republish_v2_changes_new_retrieval_without_mutating_v1(
    client, teacher_token
):
    module_id = _seed_module(title="Version one")
    version_v1 = _publish(module_id)
    token = db_token(module_id)
    with SessionLocal() as db:
        snapshot_v1 = db.get(ContentModuleVersion, version_v1).snapshot_json
        owner = db.query(User).filter(User.email == "teacher@test.io").one()
        version_service.create_version(
            db,
            module_id,
            json.dumps(_quiz_artifact(title="Version two artifact")),
            description="v2",
            created_by=owner.id,
        )
        module = db.get(ContentModule, module_id)
        module.title = "Version two"
        module.body = "Body two"
        module.summary = "Summary two"
        db.commit()
        publishing_service.publish(db, module_id, owner)
        version_v2 = db.get(ContentModule, module_id).published_version_id

    assert version_v2 != version_v1
    public = await client.get(f"{API}/content/public/activities/{token}")
    assert public.status_code == 200, public.text
    assert public.json()["title"] == "Version two"
    assert public.json()["body"] == "Body two"
    assert public.json()["published_version_id"] == version_v2

    with SessionLocal() as db:
        assert db.get(ContentModuleVersion, version_v1).snapshot_json == snapshot_v1


async def test_relevant_responses_are_no_store(client, teacher_token, learner_token):
    module_id = _seed_module()
    version_id = _publish(module_id)
    token = db_token(module_id)
    h_learner = {"Authorization": f"Bearer {learner_token}"}
    h_teacher = {"Authorization": f"Bearer {teacher_token}"}

    public = await client.get(f"{API}/content/public/activities/{token}")
    assert public.headers["cache-control"] == "no-store"

    detail = await client.get(f"{API}/content/{module_id}", headers=h_learner)
    assert detail.headers["cache-control"] == "no-store"
    teacher_detail = await client.get(f"{API}/content/{module_id}", headers=h_teacher)
    assert teacher_detail.headers["cache-control"] == "no-store"
    listing = await client.get(f"{API}/content", headers=h_learner)
    assert listing.headers["cache-control"] == "no-store"

    started = await client.post(
        f"{API}/content/public/activities/{token}/attempts",
        headers=h_learner,
        json={"published_version_id": version_id},
    )
    assert started.status_code == 200, started.text
    assert started.headers["cache-control"] == "no-store"
    attempt_id = started.json()["attempt_id"]

    fetched = await client.get(
        f"{API}/content/assessment-attempts/{attempt_id}", headers=h_learner
    )
    assert fetched.status_code == 200
    assert fetched.headers["cache-control"] == "no-store"

    submitted = await client.post(
        f"{API}/content/assessment-attempts/{attempt_id}/submit",
        headers=h_learner,
        json={"answers": [{"question_id": "1", "answer": "a"}]},
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.headers["cache-control"] == "no-store"
