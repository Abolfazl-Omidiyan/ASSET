"""Tests for assessment engine."""
from __future__ import annotations
import pytest
from app.db.session import SessionLocal
from app.models.content import ContentModule
from app.schemas.agent import AgentPayload
from app.services import content_service, publishing_service, assessment_service

async def _signup(client, email, role="learner"):
    await client.post("/api/v1/auth/signup", json={"name": role, "email": email, "password": "password123", "role": role})
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": "password123"})
    return r.json()["tokens"]["access_token"]

def _make_quiz(db, teacher_id):
    payload = AgentPayload(title="Q", text_response="body", questions=[], artifact={"type": "quiz", "title": "Q", "questions": [{"id": "1", "question": "q", "options": ["a","b"], "answer": "a", "explanation": "e"}]})
    mo = content_service.create_module(db, teacher_id=teacher_id, prompt="p", module_type="quiz", level="Intermediate", payload=payload, artifact=payload.artifact)
    return db.get(ContentModule, mo.id)

@pytest.mark.anyio
async def test_assessment_lifecycle(client):
    # teacher
    ttoken = await _signup(client, "t1@x.io", "teacher")
    with SessionLocal() as db:
        from app.models.user import User
        u = db.query(User).filter(User.email=="t1@x.io").first()
        m = _make_quiz(db, u.id)
        publishing_service.publish(db, m.id, u)
        module_id = m.id
        # get share token
        share = db.get(ContentModule, module_id).share_token
    # learner
    ltoken = await _signup(client, "l1@x.io", "learner")
    # start attempt against the version the learner was shown
    activity = await client.get(f"/api/v1/content/public/activities/{share}")
    r = await client.post(
        f"/api/v1/content/public/activities/{share}/attempts",
        headers={"Authorization": f"Bearer {ltoken}"},
        json={"published_version_id": activity.json()["published_version_id"]},
    )
    assert r.status_code == 200
    attempt_id = r.json()["attempt_id"]
    # submit correct
    r2 = await client.post(f"/api/v1/content/assessment-attempts/{attempt_id}/submit", headers={"Authorization": f"Bearer {ltoken}"}, json={"answers": [{"question_id": "1", "answer": "a"}]})
    assert r2.status_code == 200
    assert r2.json()["score"] == 1.0
    # retrieve
    r3 = await client.get(f"/api/v1/content/assessment-attempts/{attempt_id}", headers={"Authorization": f"Bearer {ltoken}"})
    assert r3.status_code == 200
    # duplicate submission idempotent
    r4 = await client.post(f"/api/v1/content/assessment-attempts/{attempt_id}/submit", headers={"Authorization": f"Bearer {ltoken}"}, json={"answers": [{"question_id": "1", "answer": "b"}]})
    assert r4.status_code == 200
    assert r4.json()["score"] == 1.0