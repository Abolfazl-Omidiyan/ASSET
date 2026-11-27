"""Tests for version-specific publishing."""
from __future__ import annotations
from app.db.session import SessionLocal
from app.models.content import ContentModule
from app.schemas.agent import AgentPayload
from app.services import content_service, publishing_service

def _make(db, teacher_id):
    payload = AgentPayload(title="T", text_response="body", questions=[], artifact={"type": "flashcard", "title": "T", "cards": [{"front": "a", "back": "b"}]})
    mo = content_service.create_module(db, teacher_id=teacher_id, prompt="p", module_type="flashcard", level="Intermediate", payload=payload, artifact=payload.artifact)
    return db.get(ContentModule, mo.id)

def test_publish_sets_token_and_version():
    with SessionLocal() as db:
        from app.models.user import User
        u = User(name="t", email="pub@x.io", role="teacher", password_hash="x")
        db.add(u); db.commit(); db.refresh(u)
        m = _make(db, u.id)
        mod = publishing_service.publish(db, m.id, u)
        assert mod.status == "published"
        assert mod.share_token
        assert mod.published_version_id == m.current_version_id

def test_unpublish_clears():
    with SessionLocal() as db:
        from app.models.user import User
        u = User(name="t", email="pub2@x.io", role="teacher", password_hash="x")
        db.add(u); db.commit(); db.refresh(u)
        m = _make(db, u.id)
        publishing_service.publish(db, m.id, u)
        m2 = publishing_service.unpublish(db, m.id, u)
        assert m2.status == "draft"
        assert m2.share_token is None
        assert m2.published_version_id is None