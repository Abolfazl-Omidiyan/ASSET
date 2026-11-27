"""Extra publishing security/isolation tests."""
from __future__ import annotations
from app.db.session import SessionLocal
from app.models.content import ContentModule
from app.schemas.agent import AgentPayload
from app.services import content_service, publishing_service, version_service

def _make(db, teacher_id):
    payload = AgentPayload(title="T", text_response="body", questions=[], artifact={"type": "flashcard", "title": "T", "cards": [{"front": "a", "back": "b"}]})
    mo = content_service.create_module(db, teacher_id=teacher_id, prompt="p", module_type="flashcard", level="Intermediate", payload=payload, artifact=payload.artifact)
    return db.get(ContentModule, mo.id)

def test_republish_preserves_token_updates_version():
    with SessionLocal() as db:
        from app.models.user import User
        u = User(name="t", email="pub3@x.io", role="teacher", password_hash="x")
        db.add(u); db.commit(); db.refresh(u)
        m = _make(db, u.id)
        publishing_service.publish(db, m.id, u)
        tok = db.get(ContentModule, m.id).share_token
        # create v2
        version_service.create_version(db, m.id, '{"type":"flashcard","title":"T","cards":[{"front":"c","back":"d"}]}', description="v2", created_by=u.id)
        db.refresh(m)
        publishing_service.publish(db, m.id, u)
        m2 = db.get(ContentModule, m.id)
        assert m2.share_token == tok
        assert m2.published_version_id == m2.current_version_id

def test_restore_does_not_change_published():
    with SessionLocal() as db:
        from app.models.user import User
        u = User(name="t", email="pub4@x.io", role="teacher", password_hash="x")
        db.add(u); db.commit(); db.refresh(u)
        m = _make(db, u.id)
        publishing_service.publish(db, m.id, u)
        pub_before = db.get(ContentModule, m.id).published_version_id
        version_service.create_version(db, m.id, '{"type":"flashcard","title":"T","cards":[{"front":"c","back":"d"}]}', description="v2", created_by=u.id)
        version_service.restore_version(db, m.id, 1, created_by=u.id)
        m2 = db.get(ContentModule, m.id)
        assert m2.published_version_id == pub_before