"""Tests for version service."""
from __future__ import annotations
from app.db.session import SessionLocal
from app.models.content import ContentModule
from app.schemas.agent import AgentPayload
from app.services import content_service, version_service

def _make(db, teacher_id):
    payload = AgentPayload(title="T", text_response="body", questions=[], artifact={"type": "flashcard", "title": "T", "cards": [{"front": "a", "back": "b"}]})
    mo = content_service.create_module(db, teacher_id=teacher_id, prompt="p", module_type="flashcard", level="Intermediate", payload=payload, artifact=payload.artifact)
    return db.get(ContentModule, mo.id)

def test_version_restore_creates_new():
    with SessionLocal() as db:
        from app.models.user import User
        u = User(name="t", email="tv@x.io", role="teacher", password_hash="x")
        db.add(u); db.commit(); db.refresh(u)
        m = _make(db, u.id)
        v1 = m.current_version_id
        v2 = version_service.create_version(db, m.id, '{"type":"flashcard","title":"T","cards":[{"front":"c","back":"d"}]}', description="v2", created_by=u.id)
        assert v2.version_number == 2
        restored = version_service.restore_version(db, m.id, 1, created_by=u.id)
        assert restored.version_number == 3
        versions = version_service.list_versions(db, m.id)
        assert len(versions) == 3