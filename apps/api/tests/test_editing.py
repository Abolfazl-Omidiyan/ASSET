"""Tests for conversational editing backend."""
from __future__ import annotations
import json
from unittest.mock import patch
from app.db.session import SessionLocal
from app.models.content import ContentModule
from app.models.user import User
from app.services import content_service, version_service, edit_service

def _make_module(db, teacher_id):
    from app.schemas.agent import AgentPayload
    payload = AgentPayload(title="T", text_response="body", questions=[], artifact={"type": "flashcard", "title": "T", "cards": [{"front": "a", "back": "b"}]})
    mo = content_service.create_module(db, teacher_id=teacher_id, prompt="p", module_type="flashcard", level="Intermediate", payload=payload, artifact=payload.artifact)
    from app.models.content import ContentModule
    return db.get(ContentModule, mo.id)

def test_preview_no_mutation():
    with SessionLocal() as db:
        # create teacher user
        u = User(name="t", email="t_edit@x.io", role="teacher", password_hash="x")
        db.add(u); db.commit(); db.refresh(u)
        m = _make_module(db, u.id)
        before = m.artifact_json
        mock_resp = {"artifact": {"type": "flashcard", "title": "T", "cards": [{"front": "a", "back": "b"}, {"front": "c", "back": "d"}]}, "change_summary": "added card"}
        with patch("app.services.edit_service.complete_json") as mc:
            mc.return_value.data = mock_resp
            mc.return_value = type("R", (), {"data": mock_resp})()
            res = edit_service.preview_edit(db, m.id, u, "add one card", m.current_version_id)
        assert res["validation_ok"] is True
        # no mutation
        db.refresh(m)
        assert m.artifact_json == before

def test_apply_creates_version():
    with SessionLocal() as db:
        u = User(name="t2", email="t2_edit@x.io", role="teacher", password_hash="x")
        db.add(u); db.commit(); db.refresh(u)
        m = _make_module(db, u.id)
        art = {"type": "flashcard", "title": "T", "cards": [{"front": "a", "back": "b"}, {"front": "c", "back": "d"}]}
        res = edit_service.apply_edit(db, m.id, u, "add card", art, m.current_version_id, "added")
        assert res["version_number"] >= 2
        versions = version_service.list_versions(db, m.id)
        assert len(versions) >= 2