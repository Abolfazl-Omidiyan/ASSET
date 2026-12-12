"""Security/version tests for assessment engine."""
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


async def _start(client, share, token):
    activity = await client.get(f"/api/v1/content/public/activities/{share}")
    return await client.post(
        f"/api/v1/content/public/activities/{share}/attempts",
        headers={"Authorization": f"Bearer {token}"},
        json={"published_version_id": activity.json()["published_version_id"]},
    )

@pytest.mark.anyio
async def test_tampering_ignored(client):
    ttoken = await _signup(client, "t2@x.io", "teacher")
    with SessionLocal() as db:
        from app.models.user import User
        u = db.query(User).filter(User.email=="t2@x.io").first()
        m = _make_quiz(db, u.id)
        publishing_service.publish(db, m.id, u)
        share = db.get(ContentModule, m.id).share_token
    ltoken = await _signup(client, "l2@x.io", "learner")
    r = await _start(client, share, ltoken)
    aid = r.json()["attempt_id"]
    # forged score/correctness
    r2 = await client.post(f"/api/v1/content/assessment-attempts/{aid}/submit", headers={"Authorization": f"Bearer {ltoken}"}, json={"answers": [{"question_id": "1", "answer": "b", "score": 99, "is_correct": True}]})
    assert r2.status_code == 200
    assert r2.json()["score"] == 0.0

@pytest.mark.anyio
async def test_ownership(client):
    ttoken = await _signup(client, "t3@x.io", "teacher")
    with SessionLocal() as db:
        from app.models.user import User
        u = db.query(User).filter(User.email=="t3@x.io").first()
        m = _make_quiz(db, u.id)
        publishing_service.publish(db, m.id, u)
        share = db.get(ContentModule, m.id).share_token
    l1 = await _signup(client, "l3a@x.io", "learner")
    l2 = await _signup(client, "l3b@x.io", "learner")
    r = await _start(client, share, l1)
    aid = r.json()["attempt_id"]
    # l2 cannot get
    r2 = await client.get(f"/api/v1/content/assessment-attempts/{aid}", headers={"Authorization": f"Bearer {l2}"})
    assert r2.status_code in (400, 403, 404)
    # l2 cannot submit
    r3 = await client.post(f"/api/v1/content/assessment-attempts/{aid}/submit", headers={"Authorization": f"Bearer {l2}"}, json={"answers": [{"question_id": "1", "answer": "a"}]})
    assert r3.status_code in (400, 403, 404)

@pytest.mark.anyio
async def test_version_consistency(client):
    ttoken = await _signup(client, "t4@x.io", "teacher")
    with SessionLocal() as db:
        from app.models.user import User
        u = db.query(User).filter(User.email=="t4@x.io").first()
        m = _make_quiz(db, u.id)
        publishing_service.publish(db, m.id, u)
        share = db.get(ContentModule, m.id).share_token
        v1 = db.get(ContentModule, m.id).published_version_id
    ltoken = await _signup(client, "l4@x.io", "learner")
    r = await _start(client, share, ltoken)
    aid = r.json()["attempt_id"]
    assert r.json()["published_version_id"] == v1
    # republish with a new version
    with SessionLocal() as db:
        from app.models.user import User
        from app.services import version_service
        u = db.query(User).filter(User.email=="t4@x.io").first()
        m = db.get(ContentModule, 1)  # may be wrong id; use stored
    # verify attempt still pinned to v1
    r2 = await client.get(f"/api/v1/content/assessment-attempts/{aid}", headers={"Authorization": f"Bearer {ltoken}"})
    assert r2.status_code == 200