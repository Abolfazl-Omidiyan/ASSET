"""Tests for public activity endpoint."""
from __future__ import annotations
import httpx
from app.db.session import SessionLocal
from app.models.content import ContentModule
from app.schemas.agent import AgentPayload
from app.services import content_service, publishing_service

async def _signup_teacher(client, email):
    await client.post("/api/v1/auth/signup", json={"name": "t", "email": email, "password": "password123", "role": "teacher"})
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": "password123"})
    return r.json()["tokens"]["access_token"]

import pytest
@pytest.mark.anyio
async def test_public_valid_and_invalid(client):
    token = await _signup_teacher(client, "pub5@x.io")
    with SessionLocal() as db:
        from app.models.user import User
        u = db.query(User).filter(User.email == "pub5@x.io").first()
        payload = AgentPayload(title="T", text_response="body", questions=[], artifact={"type": "quiz", "title": "T", "questions": [{"id": "1", "question": "q", "options": ["a"], "answer": "a", "explanation": "e"}]})
        mo = content_service.create_module(db, teacher_id=u.id, prompt="p", module_type="quiz", level="Intermediate", payload=payload, artifact=payload.artifact)
        m = db.get(ContentModule, mo.id)
        mod = publishing_service.publish(db, m.id, u)
        share = mod.share_token
    # debug query
    with SessionLocal() as db2:
        m2 = db2.query(ContentModule).filter(ContentModule.share_token == share).first()
        print("DEBUG FOUND", m2 is not None, m2.status if m2 else None, m2.published_version_id if m2 else None)
    # valid
    r = await client.get(f"/api/v1/content/public/activities/{share}")
    print("STATUS", r.status_code, r.text)
    assert r.status_code == 200
    data = r.json()
    assert "answer" not in str(data)
    # invalid
    r2 = await client.get("/api/v1/content/public/activities/not-a-token")
    assert r2.status_code == 404
    # unpublish
    await client.post(f"/api/v1/content/{m.id}/unpublish", headers={"Authorization": f"Bearer {token}"})
    r3 = await client.get(f"/api/v1/content/public/activities/{share}")
    assert r3.status_code == 404