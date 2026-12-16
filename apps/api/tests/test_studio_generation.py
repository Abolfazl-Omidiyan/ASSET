"""Phase 3: project-scoped conversational generation and revision."""

from __future__ import annotations

import json

import pytest

from app.agents import orchestrator, planner
from app.agents.orchestrator import PipelineOutcome
from app.agents.planner import ModulePlan
from app.agents.verifier import VerificationResult
from app.db.session import SessionLocal
from app.models.content import ContentModule
from app.models.studio_job import StudioJob
from app.models.studio_project import StudioProject
from app.models.user import User
from app.schemas.agent import AgentPayload
from app.schemas.requirements import ClarificationQuestion, GenerationBrief
from app.services import chat_service, content_service, edit_service

API = "/api/v1"
pytestmark = pytest.mark.anyio


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _quiz_artifact(answer: str = "a", title: str = "Studio artifact") -> dict:
    return {
        "type": "quiz",
        "title": title,
        "questions": [
            {
                "id": "1",
                "question": "Pick one",
                "options": ["a", "b"],
                "answer": answer,
                "explanation": "private explanation",
            }
        ],
    }


def _outcome(answer: str = "a", passed: bool = True) -> PipelineOutcome:
    payload = AgentPayload(
        title="Studio artifact",
        text_response="Generated body",
        questions=[],
        artifact=_quiz_artifact(answer),
    )
    return PipelineOutcome(
        payload=payload,
        plan=ModulePlan(title="Studio plan"),
        verification=VerificationResult(
            score=0.9 if passed else 0.2,
            passed=passed,
            issues=[],
            repaired=False,
            payload=payload,
        ),
        confidence=0.9 if passed else 0.2,
        status="verified" if passed else "needs_review",
        issues=[],
        steps=1,
    )


async def _create_project(client, token: str, title: str) -> dict:
    res = await client.post(
        f"{API}/studio/projects",
        headers=_headers(token),
        json={"title": title},
    )
    assert res.status_code == 201, res.text
    return res.json()


def _events(text: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for frame in text.split("\n\n"):
        name = ""
        data = ""
        for line in frame.splitlines():
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                data += line[5:].strip()
        if name and data:
            events.append((name, json.loads(data)))
    return events


async def test_initial_generation_stream_persists_artifact(
    client, teacher_token, monkeypatch
):
    brief = GenerationBrief(
        title="Quiz app",
        original_request="Make a short quiz",
        proficiency_level="Intermediate",
        module_type="quiz",
        status="ready",
    )
    monkeypatch.setattr(
        planner, "analyze_requirements", lambda **_: brief
    )
    monkeypatch.setattr(
        orchestrator, "build_module", lambda **_: _outcome()
    )
    project = await _create_project(client, teacher_token, "Initial generation")

    res = await client.post(
        f"{API}/studio/projects/{project['id']}/stream",
        headers=_headers(teacher_token),
        json={"text": "Make a short quiz"},
    )
    assert res.status_code == 200, res.text
    assert res.headers["content-type"].startswith("text/event-stream")
    events = _events(res.text)
    names = [name for name, _ in events]
    assert names == [
        "status",
        "status",
        "plan",
        "artifact",
        "version",
        "preview_ready",
        "delta",
        "done",
    ]
    assert events[0][1]["user_message_id"] > 0
    assert events[3][1]["module_id"] > 0
    assert events[5][1]["version_id"] > 0

    with SessionLocal() as db:
        row = db.get(StudioProject, project["id"])
        assert row.content_module_id is not None
        module = db.get(ContentModule, row.content_module_id)
        assert module.current_version_id is not None

    messages = await client.get(
        f"{API}/studio/projects/{project['id']}/messages",
        headers=_headers(teacher_token),
    )
    assert messages.status_code == 200
    assert [m["sender"] for m in messages.json()] == ["user", "ai"]
    assert all(m["id"] for m in messages.json())

    with SessionLocal() as db:
        assert (
            db.query(StudioJob)
            .filter(StudioJob.project_id == project["id"], StudioJob.active_key.isnot(None))
            .count()
            == 0
        )


async def test_clarification_creates_no_artifact(
    client, teacher_token, monkeypatch
):
    brief = GenerationBrief(
        title="Needs details",
        original_request="Make something",
        module_type="quiz",
        status="needs_clarification",
        clarification_questions=[
            ClarificationQuestion(id="level", question="What level?")
        ],
    )
    monkeypatch.setattr(
        planner, "analyze_requirements", lambda **_: brief
    )
    project = await _create_project(client, teacher_token, "Clarification")

    res = await client.post(
        f"{API}/studio/projects/{project['id']}/stream",
        headers=_headers(teacher_token),
        json={"text": "Make something"},
    )
    assert res.status_code == 200
    events = _events(res.text)
    assert "clarification" in [name for name, _ in events]
    assert "artifact" not in [name for name, _ in events]
    with SessionLocal() as db:
        assert db.get(StudioProject, project["id"]).content_module_id is None


async def test_revision_creates_new_version_and_preserves_old(
    client, teacher_token, monkeypatch
):
    with SessionLocal() as db:
        teacher = db.query(User).filter_by(email="teacher@test.io").one()
        module = content_service.create_module(
            db,
            teacher_id=teacher.id,
            prompt="revision base",
            module_type="quiz",
            level="Intermediate",
            payload=AgentPayload(
                title="Revision base",
                text_response="body",
                questions=[],
                artifact=_quiz_artifact(),
            ),
            status="pending",
            artifact=_quiz_artifact(),
        )
        module_id = module.id
        old_version = module.current_version_id
    assert old_version

    created = await client.post(
        f"{API}/studio/projects",
        headers=_headers(teacher_token),
        json={"title": "Revision project", "content_module_id": module_id},
    )
    assert created.status_code == 201, created.text
    project = created.json()

    proposed = _quiz_artifact(answer="b", title="Revised artifact")
    monkeypatch.setattr(
        edit_service,
        "preview_edit",
        lambda db, module_id, user, instruction, current_version_id: {
            "module_id": module_id,
            "current_version_id": current_version_id,
            "proposed_artifact": proposed,
            "change_summary": "changed answer",
            "validation_ok": True,
            "issues": [],
        },
    )

    res = await client.post(
        f"{API}/studio/projects/{project['id']}/stream",
        headers=_headers(teacher_token),
        json={"text": "Change the correct answer"},
    )
    assert res.status_code == 200, res.text
    events = _events(res.text)
    assert "version" in [name for name, _ in events]
    assert "preview_ready" in [name for name, _ in events]

    with SessionLocal() as db:
        row = db.get(StudioProject, project["id"])
        assert row.content_module_id == module_id
        module = db.get(ContentModule, module_id)
        assert module.current_version_id != old_version
        assert module.current_version_id is not None
        assert json.loads(module.artifact_json)["title"] == "Revised artifact"


async def test_failed_generation_leaves_project_unlinked(
    client, teacher_token, monkeypatch
):
    brief = GenerationBrief(
        title="Quiz app",
        original_request="Make a quiz",
        module_type="quiz",
        proficiency_level="Intermediate",
        status="ready",
    )
    monkeypatch.setattr(planner, "analyze_requirements", lambda **_: brief)
    monkeypatch.setattr(
        orchestrator, "build_module", lambda **_: _outcome(passed=False)
    )
    project = await _create_project(client, teacher_token, "Failed generation")

    res = await client.post(
        f"{API}/studio/projects/{project['id']}/stream",
        headers=_headers(teacher_token),
        json={"text": "Make a quiz"},
    )
    assert res.status_code == 200
    events = _events(res.text)
    assert "error" in [name for name, _ in events]
    assert "artifact" not in [name for name, _ in events]
    with SessionLocal() as db:
        assert db.get(StudioProject, project["id"]).content_module_id is None


async def test_failed_revision_preserves_current_version(
    client, teacher_token, monkeypatch
):
    with SessionLocal() as db:
        teacher = db.query(User).filter_by(email="teacher@test.io").one()
        module = content_service.create_module(
            db,
            teacher_id=teacher.id,
            prompt="failed revision",
            module_type="quiz",
            level="Intermediate",
            payload=AgentPayload(
                title="Failed revision",
                text_response="body",
                questions=[],
                artifact=_quiz_artifact(),
            ),
            status="pending",
            artifact=_quiz_artifact(),
        )
        module_id = module.id
        current_version = module.current_version_id
    assert current_version

    created = await client.post(
        f"{API}/studio/projects",
        headers=_headers(teacher_token),
        json={"title": "Failed revision project", "content_module_id": module_id},
    )
    project = created.json()
    monkeypatch.setattr(
        edit_service,
        "preview_edit",
        lambda db, module_id, user, instruction, current_version_id: {
            "module_id": module_id,
            "current_version_id": current_version_id,
            "proposed_artifact": _quiz_artifact(),
            "change_summary": "No safe change",
            "validation_ok": False,
            "issues": ["ambiguous"],
        },
    )

    res = await client.post(
        f"{API}/studio/projects/{project['id']}/stream",
        headers=_headers(teacher_token),
        json={"text": "Make it better somehow"},
    )
    events = _events(res.text)
    assert "error" in [name for name, _ in events]
    with SessionLocal() as db:
        assert db.get(ContentModule, module_id).current_version_id == current_version


async def test_duplicate_active_job_is_rejected(
    client, teacher_token
):
    project = await _create_project(client, teacher_token, "Duplicate job")
    with SessionLocal() as db:
        owner = db.query(User).filter_by(email="teacher@test.io").one()
        message = chat_service.add_message(
            db, owner.id, project["chat_session_id"], "user", "first"
        )
        db.add(
            StudioJob(
                id="sj_manual_active",
                project_id=project["id"],
                owner_id=owner.id,
                user_message_id=message.id,
                job_type="initial_generation",
                status="queued",
                idempotency_key="manual-active-key",
                active_key=project["id"],
                attempt_count=0,
            )
        )
        db.commit()

    res = await client.post(
        f"{API}/studio/projects/{project['id']}/stream",
        headers=_headers(teacher_token),
        json={"text": "Generate", "idempotency_key": "second-key"},
    )
    assert res.status_code == 409


async def test_user_message_persistence_failure_does_not_generate(
    client, teacher_token, monkeypatch
):
    project = await _create_project(client, teacher_token, "Persistence failure")

    def fail(*args, **kwargs):
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(chat_service, "add_message", fail)
    with pytest.raises(RuntimeError, match="database unavailable"):
        await client.post(
            f"{API}/studio/projects/{project['id']}/stream",
            headers=_headers(teacher_token),
            json={"text": "Generate"},
        )
    with SessionLocal() as db:
        assert db.get(StudioProject, project["id"]).content_module_id is None


async def test_initial_game_generation_persists_typed_artifact(
    client, teacher_token, monkeypatch
):
    from app.games.catalogue import CATALOGUE_BY_ID
    from app.schemas.game import GameArtifactV2

    entry = CATALOGUE_BY_ID["vocab.word_matching"]
    game_artifact = GameArtifactV2.model_validate(
        {
            "type": "game",
            "schema_version": 2,
            "game_type": "vocab.word_matching",
            "category": entry.category,
            "skill": entry.primary_skill,
            "title": entry.name,
            "instructions": "Match each word to its meaning.",
            "rounds": [
                {
                    "mechanic": "choice",
                    "prompt": "Pick the meaning of 'travel'?",
                    "interaction": {
                        "options": [
                            {"id": "a", "text": "Journey"},
                            {"id": "b", "text": "House"},
                        ],
                        "multi_select": False,
                    },
                    "evaluation": {"correct_option_ids": ["a"], "points": 1},
                }
            ],
        }
    ).model_dump()
    brief = GenerationBrief(
        title="Word game",
        original_request="Make a word matching game",
        proficiency_level="Beginner",
        module_type="game",
        status="ready",
    )
    captured: dict = {}

    def fake_build_module(**kwargs):
        captured.update(kwargs)
        payload = AgentPayload(
            title="Word game",
            text_response="Match the words",
            questions=[],
            artifact=game_artifact,
        )
        return PipelineOutcome(
            payload=payload,
            plan=ModulePlan(title="Word game plan"),
            verification=VerificationResult(
                score=0.9, passed=True, issues=[], repaired=False, payload=payload
            ),
            confidence=0.9,
            status="verified",
            issues=[],
            steps=3,
        )

    monkeypatch.setattr(planner, "analyze_requirements", lambda **_: brief)
    monkeypatch.setattr(orchestrator, "build_module", fake_build_module)
    project = await _create_project(client, teacher_token, "Game generation")

    res = await client.post(
        f"{API}/studio/projects/{project['id']}/stream",
        headers=_headers(teacher_token),
        json={"text": "Make a word matching game"},
    )
    assert res.status_code == 200, res.text
    assert captured.get("module_type") == "game"

    with SessionLocal() as db:
        row = db.get(StudioProject, project["id"])
        assert row.content_module_id is not None
        module = db.get(ContentModule, row.content_module_id)
        assert module.module_type == "game"
        artifact = json.loads(module.artifact_json)
        assert artifact["game_type"] == "vocab.word_matching"

    got = await client.get(
        f"{API}/content/{row.content_module_id}", headers=_headers(teacher_token)
    )
    assert got.status_code == 200, got.text
    assert got.json()["artifact"]["game_type"] == "vocab.word_matching"
