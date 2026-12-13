"""Persistence integration tests for typed artifacts."""
from __future__ import annotations
import json
from app.db.session import SessionLocal
from app.models.content import ContentModule
from app.models.user import User
from app.schemas.agent import AgentPayload
from app.services import content_service


def _teacher(db, email: str) -> User:
    user = User(name="artifact teacher", email=email, role="teacher", password_hash="x")
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def test_artifact_persist_and_retrieve():
    with SessionLocal() as db:
        teacher = _teacher(db, "artifact_persist@x.io")
        payload = AgentPayload(title="T", text_response="body", questions=[], artifact={"type": "flashcard", "title": "T", "cards": [{"front": "a", "back": "b"}]})
        module = content_service.create_module(db, teacher_id=teacher.id, prompt="p", module_type="flashcard", level="Intermediate", payload=payload, artifact=payload.artifact)
        assert module.artifact is not None
        assert module.artifact["type"] == "flashcard"
        # retrieve
        m = db.get(ContentModule, module.id)
        assert json.loads(m.artifact_json)["type"] == "flashcard"

def test_legacy_no_artifact():
    with SessionLocal() as db:
        teacher = _teacher(db, "artifact_legacy@x.io")
        payload = AgentPayload(title="L", text_response="body", questions=[])
        module = content_service.create_module(db, teacher_id=teacher.id, prompt="p", module_type="quiz", level="Intermediate", payload=payload)
        assert module.artifact is None