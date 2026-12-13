"""Phase 1: persistent AI Studio project foundation."""

from __future__ import annotations

import json

import pytest

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.chat import ChatHistory
from app.models.content import ContentModule
from app.models.content_version import ContentModuleVersion
from app.models.studio_project import StudioProject
from app.models.user import User
from app.schemas.agent import AgentPayload
from app.services import chat_service, content_service, publishing_service, version_service

API = "/api/v1/studio"
pytestmark = pytest.mark.anyio


async def _signup_and_login(client, email: str, role: str = "teacher") -> str:
    await client.post(
        "/api/v1/auth/signup",
        json={"name": role, "email": email, "password": "password123", "role": role},
    )
    res = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "password123"},
    )
    return res.json()["tokens"]["access_token"]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _module(owner_email: str, title: str = "Studio module") -> int:
    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == owner_email).one()
        created = content_service.create_module(
            db,
            teacher_id=owner.id,
            prompt=f"studio {title}",
            module_type="flashcard",
            level="Intermediate",
            payload=AgentPayload(
                title=title,
                text_response="body",
                questions=[],
                artifact={"type": "flashcard", "title": title, "cards": []},
            ),
            status="pending",
            artifact={"type": "flashcard", "title": title, "cards": []},
        )
        return created.id


def _chat(owner_email: str, session_id: str) -> None:
    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == owner_email).one()
        chat_service.add_message(db, owner.id, session_id, "user", "hello")


async def _admin_token(client, monkeypatch, email: str) -> str:
    monkeypatch.setattr(settings, "admin_emails", [email])
    return await _signup_and_login(client, email)


async def test_create_list_get_update_project(client, teacher_token, monkeypatch):
    h_teacher = _headers(teacher_token)
    created = await client.post(
        f"{API}/projects",
        headers=h_teacher,
        json={"title": "My first app"},
    )
    assert created.status_code == 201, created.text
    project = created.json()
    assert project["title"] == "My first app"
    assert project["status"] == "draft"
    assert project["chat_session_id"].startswith("studio_")
    project_id = project["id"]

    listing = await client.get(f"{API}/projects", headers=h_teacher)
    assert listing.status_code == 200
    assert any(row["id"] == project_id for row in listing.json())

    detail = await client.get(f"{API}/projects/{project_id}", headers=h_teacher)
    assert detail.status_code == 200

    updated = await client.patch(
        f"{API}/projects/{project_id}",
        headers=h_teacher,
        json={"title": "Renamed app", "status": "active"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["title"] == "Renamed app"
    assert updated.json()["status"] == "active"

    admin = await _admin_token(client, monkeypatch, "studio-admin@example.com")
    admin_update = await client.patch(
        f"{API}/projects/{project_id}",
        headers=_headers(admin),
        json={"status": "archived"},
    )
    assert admin_update.status_code == 200
    assert admin_update.json()["status"] == "archived"

    admin_module = _module("studio-admin@example.com", "Admin module")
    inconsistent = await client.patch(
        f"{API}/projects/{project_id}",
        headers=_headers(admin),
        json={"content_module_id": admin_module},
    )
    assert inconsistent.status_code == 400


async def test_project_links_existing_module_and_chat_session(
    client, teacher_token
):
    h_teacher = _headers(teacher_token)
    module_id = _module("teacher@test.io")
    session_id = "studio-existing-session"
    _chat("teacher@test.io", session_id)

    created = await client.post(
        f"{API}/projects",
        headers=h_teacher,
        json={
            "title": "Linked app",
            "content_module_id": module_id,
            "chat_session_id": session_id,
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["content_module_id"] == module_id
    assert created.json()["chat_session_id"] == session_id


async def test_invalid_module_and_chat_associations_are_rejected(
    client, teacher_token
):
    h_teacher = _headers(teacher_token)
    await _signup_and_login(client, "studio-other@test.io")
    other_module = _module("studio-other@test.io")
    _chat("studio-other@test.io", "other-user-session")

    bad_module = await client.post(
        f"{API}/projects",
        headers=h_teacher,
        json={"title": "Bad module", "content_module_id": other_module},
    )
    assert bad_module.status_code == 400

    bad_chat = await client.post(
        f"{API}/projects",
        headers=h_teacher,
        json={"title": "Bad chat", "chat_session_id": "other-user-session"},
    )
    assert bad_chat.status_code == 400
    assert "Invalid chat session" in bad_chat.json()["detail"]


async def test_owner_isolation_and_admin_access(
    client, teacher_token, monkeypatch
):
    h_teacher = _headers(teacher_token)
    created = await client.post(
        f"{API}/projects",
        headers=h_teacher,
        json={"title": "Private app"},
    )
    project_id = created.json()["id"]

    other = await _signup_and_login(client, "studio-reader@test.io", "learner")
    h_other = _headers(other)
    denied = await client.get(f"{API}/projects/{project_id}", headers=h_other)
    assert denied.status_code == 404
    other_list = await client.get(f"{API}/projects", headers=h_other)
    assert other_list.status_code == 200
    assert all(row["id"] != project_id for row in other_list.json())

    admin = await _admin_token(client, monkeypatch, "studio-admin2@example.com")
    admin_get = await client.get(
        f"{API}/projects/{project_id}", headers=_headers(admin)
    )
    assert admin_get.status_code == 200
    admin_list = await client.get(f"{API}/projects", headers=_headers(admin))
    assert any(row["id"] == project_id for row in admin_list.json())


async def test_unique_module_and_chat_links(client, teacher_token):
    h_teacher = _headers(teacher_token)
    module_id = _module("teacher@test.io", "Unique module")
    session_id = "studio-unique-session"
    _chat("teacher@test.io", session_id)

    first = await client.post(
        f"{API}/projects",
        headers=h_teacher,
        json={
            "title": "First",
            "content_module_id": module_id,
            "chat_session_id": session_id,
        },
    )
    assert first.status_code == 201

    duplicate_module = await client.post(
        f"{API}/projects",
        headers=h_teacher,
        json={"title": "Second", "content_module_id": module_id},
    )
    assert duplicate_module.status_code == 409

    duplicate_chat = await client.post(
        f"{API}/projects",
        headers=h_teacher,
        json={"title": "Third", "chat_session_id": session_id},
    )
    assert duplicate_chat.status_code == 409


async def test_project_messages_are_scoped_to_project_owner(client, teacher_token):
    h_teacher = _headers(teacher_token)
    created = await client.post(
        f"{API}/projects",
        headers=h_teacher,
        json={"title": "Chat app"},
    )
    project_id = created.json()["id"]

    posted = await client.post(
        f"{API}/projects/{project_id}/messages",
        headers=h_teacher,
        json={"text": "Build a flashcard app"},
    )
    assert posted.status_code == 201, posted.text
    assert posted.json()["sender"] == "user"

    messages = await client.get(
        f"{API}/projects/{project_id}/messages", headers=h_teacher
    )
    assert messages.status_code == 200
    assert [row["text"] for row in messages.json()] == ["Build a flashcard app"]

    other = await _signup_and_login(client, "studio-message-other@test.io")
    denied = await client.get(
        f"{API}/projects/{project_id}/messages", headers=_headers(other)
    )
    assert denied.status_code == 404


async def test_version_history_preview_and_restore(client, teacher_token):
    h_teacher = _headers(teacher_token)
    module_id = _module("teacher@test.io", "Versioned module")
    created = await client.post(
        f"{API}/projects",
        headers=h_teacher,
        json={"title": "Version project", "content_module_id": module_id},
    )
    project_id = created.json()["id"]

    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == "teacher@test.io").one()
        v2 = version_service.create_version(
            db,
            module_id,
            json.dumps(
                {"type": "flashcard", "title": "V2", "cards": [{"front": "v2", "back": "b"}]}
            ),
            description="second version",
            created_by=owner.id,
        )
        v2_id = v2.id
        v1 = (
            db.query(ContentModuleVersion)
            .filter_by(module_id=module_id, version_number=1)
            .one()
        )
        v1_id = v1.id

    history = await client.get(f"{API}/projects/{project_id}/versions", headers=h_teacher)
    assert history.status_code == 200, history.text
    rows = history.json()
    assert [row["id"] for row in rows][:2] == [v2_id, v1_id]
    assert rows[0]["is_current"] is True

    detail = await client.get(
        f"{API}/projects/{project_id}/versions/{v1_id}", headers=h_teacher
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["artifact"]["title"] == "Versioned module"
    assert detail.json()["is_current"] is False

    current_restore = await client.post(
        f"{API}/projects/{project_id}/versions/{v2_id}/restore", headers=h_teacher
    )
    assert current_restore.status_code == 409

    restored = await client.post(
        f"{API}/projects/{project_id}/versions/{v1_id}/restore", headers=h_teacher
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["previous_version_id"] == v1_id
    assert restored.json()["new_version_id"] != v1_id
    assert restored.json()["artifact"]["title"] == "Versioned module"

    after = await client.get(f"{API}/projects/{project_id}/versions", headers=h_teacher)
    assert len(after.json()) == 3
    assert any(row["id"] == v1_id for row in after.json())

    other = await _signup_and_login(client, "studio-version-other@test.io")
    denied = await client.get(
        f"{API}/projects/{project_id}/versions", headers=_headers(other)
    )
    assert denied.status_code == 404


async def test_delete_project_preserves_module_and_chat(client, teacher_token):
    h_teacher = _headers(teacher_token)
    module_id = _module("teacher@test.io", "Preserved module")
    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == "teacher@test.io").one()
        published = publishing_service.publish(db, module_id, owner)
        share_token = published.share_token
    assert share_token
    session_id = "studio-preserved-session"
    _chat("teacher@test.io", session_id)
    created = await client.post(
        f"{API}/projects",
        headers=h_teacher,
        json={
            "title": "Delete me",
            "content_module_id": module_id,
            "chat_session_id": session_id,
        },
    )
    project_id = created.json()["id"]

    deleted = await client.delete(f"{API}/projects/{project_id}", headers=h_teacher)
    assert deleted.status_code == 204
    with SessionLocal() as db:
        assert db.get(StudioProject, project_id) is None
        module = db.get(ContentModule, module_id)
        assert module is not None
        assert module.status == "published"
        assert module.share_token == share_token
        assert (
            db.query(ChatHistory)
            .filter(ChatHistory.session_id == session_id)
            .count()
            == 1
        )
