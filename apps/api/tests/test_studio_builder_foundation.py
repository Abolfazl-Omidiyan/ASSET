"""Phase 9C-1: Builder foundation (mock executor, additive app projects).

Covers: kind defaults/rejection, app create job lifecycle + version
persistence, build-failure false-success prevention, edit→v2 with v1
preservation, restore, ownership isolation, terminal-job immutability
(cancellation design), path validation, and the no-execution guarantee.
"""

from __future__ import annotations

import time
import uuid

import httpx
import pytest
from fastapi import HTTPException

from app.db.session import SessionLocal
from app.models.studio_app import StudioAppVersion
from app.models.studio_job import StudioJob, StudioJobEvent
from app.models.studio_project import StudioProject
from app.models.user import User
from app.services import studio_job_service, studio_project_service
from app.services.builder import service as studio_builder_service
from app.services.builder.mock_executor import MockExecutor
from app.services.builder.types import BuilderError, BuildRequest, validate_files

API = "/api/v1"
pytestmark = pytest.mark.anyio


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _signup(client: httpx.AsyncClient, email: str, role: str = "teacher") -> str:
    await client.post(
        f"{API}/auth/signup",
        json={"name": "builder tester", "email": email, "password": "password123", "role": role},
    )
    res = await client.post(f"{API}/auth/login", json={"email": email, "password": "password123"})
    return res.json()["tokens"]["access_token"]


async def _create_app_project(client, token: str, title: str = "Builder app") -> dict:
    res = await client.post(
        f"{API}/studio/projects", headers=_headers(token), json={"title": title, "kind": "app"}
    )
    assert res.status_code == 201, res.text
    return res.json()


def _submit(db, project_id: int, owner_id: int, text: str, key: str):
    project = db.get(StudioProject, project_id)
    owner = db.get(User, owner_id)
    job, _created = studio_job_service.create_or_get_job(db, project, owner, text, key)
    return job.id


def _wait_job(job_id: str, timeout: float = 20.0) -> StudioJob:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with SessionLocal() as db:
            job = db.get(StudioJob, job_id)
            if job is not None and job.status in {"succeeded", "failed", "awaiting_clarification", "cancelled"}:
                return job
        time.sleep(0.1)
    raise AssertionError(f"job {job_id} did not finish")


def _run_job(client_token_project, text: str, key: str) -> StudioJob:
    project_id, owner_id = client_token_project
    with SessionLocal() as db:
        job_id = _submit(db, project_id, owner_id, text, key)
    return _wait_job(job_id)


async def _make_project(client, teacher_token) -> tuple[int, int]:
    project = await _create_app_project(client, teacher_token)
    with SessionLocal() as db:
        row = db.get(StudioProject, project["id"])
        return row.id, row.owner_id


# --- Creation contract --------------------------------------------------------


async def test_kind_defaults_to_artifact_and_app_rejects_module(client, teacher_token):
    res = await client.post(
        f"{API}/studio/projects", headers=_headers(teacher_token), json={"title": "plain"}
    )
    assert res.status_code == 201, res.text
    assert res.json()["kind"] == "artifact"

    res = await client.post(
        f"{API}/studio/projects",
        headers=_headers(teacher_token),
        json={"title": "bad combo", "kind": "app", "content_module_id": 12345},
    )
    assert res.status_code == 400, res.text


# --- Create flow ----------------------------------------------------------------


async def test_app_create_job_persists_version_and_preview(client, teacher_token):
    project_id, owner_id = await _make_project(client, teacher_token)
    finished = _run_job((project_id, owner_id), "Build a travel quiz app", f"9c1-{uuid.uuid4().hex[:8]}")
    assert finished.status == "succeeded", finished.error_message
    assert finished.job_type == "app_create"
    assert finished.result_version_id is not None

    with SessionLocal() as db:
        project = db.get(StudioProject, project_id)
        version = db.get(StudioAppVersion, finished.result_version_id)
        assert project.current_app_version_id == version.id
        assert version.version_number == 1
        assert version.artifact_key
        files = studio_builder_service.get_app_file(db, project, version.id, "src/App.tsx")
        assert "Build a travel quiz app" in files["content"]

        events = (
            db.query(StudioJobEvent).filter_by(job_id=finished.id).order_by(StudioJobEvent.seq).all()
        )
        kinds = [e.event_type for e in events]
        assert "preview_ready" in kinds and kinds[-1] == "done"
        preview = next(e for e in events if e.event_type == "preview_ready")
        assert "mock://preview" in preview.payload_json


async def test_app_build_failure_has_no_false_success(client, teacher_token):
    project_id, owner_id = await _make_project(client, teacher_token)
    finished = _run_job(
        (project_id, owner_id),
        "Build an app that contains BUILD_FAIL marker",
        f"9c1-{uuid.uuid4().hex[:8]}",
    )
    assert finished.status == "failed"
    assert finished.error_code == "build_failed"
    assert finished.result_version_id is None
    with SessionLocal() as db:
        project = db.get(StudioProject, project_id)
        assert project.current_app_version_id is None
        assert db.query(StudioAppVersion).filter_by(project_id=project_id).count() == 0
        events = db.query(StudioJobEvent).filter_by(job_id=finished.id).all()
        assert not any(e.event_type == "preview_ready" for e in events)
        assert any(e.event_type == "error" for e in events)


async def test_app_edit_creates_v2_and_preserves_v1(client, teacher_token):
    project_id, owner_id = await _make_project(client, teacher_token)
    first = _run_job((project_id, owner_id), "Build a travel quiz app", f"9c1-{uuid.uuid4().hex[:8]}")
    assert first.status == "succeeded"
    second = _run_job((project_id, owner_id), "Add a dark mode toggle", f"9c1-{uuid.uuid4().hex[:8]}")
    assert second.status == "succeeded", second.error_message
    assert second.job_type == "app_edit"

    with SessionLocal() as db:
        project = db.get(StudioProject, project_id)
        versions = studio_builder_service.list_app_versions(db, project)
        assert [v.version_number for v in versions] == [2, 1]
        v1 = studio_builder_service.get_app_file(db, project, versions[1].id, "src/App.tsx")
        v2 = studio_builder_service.get_app_file(db, project, versions[0].id, "src/App.tsx")
        assert "Build a travel quiz app" in v1["content"]
        assert "dark mode" in v2["content"]
        assert project.current_app_version_id == versions[0].id


async def test_restore_app_version_appends_new_version(client, teacher_token):
    project_id, owner_id = await _make_project(client, teacher_token)
    _run_job((project_id, owner_id), "Build a travel quiz app", f"9c1-{uuid.uuid4().hex[:8]}")
    _run_job((project_id, owner_id), "Add a dark mode toggle", f"9c1-{uuid.uuid4().hex[:8]}")

    with SessionLocal() as db:
        project = db.get(StudioProject, project_id)
        owner = db.get(User, owner_id)
        versions = studio_builder_service.list_app_versions(db, project)
        v1_id = versions[-1].id
        restored = studio_builder_service.restore_app_version(db, project, owner, v1_id)
        assert restored.version_number == 3
        assert restored.manifest_json == versions[-1].manifest_json
        assert db.get(StudioProject, project_id).current_app_version_id == restored.id
        with pytest.raises(HTTPException) as excinfo:
            studio_builder_service.restore_app_version(db, project, owner, restored.id)
        assert excinfo.value.status_code == 409


# --- Ownership / isolation ------------------------------------------------------


async def test_other_user_cannot_access_app_project_or_files(client, teacher_token):
    project_id, owner_id = await _make_project(client, teacher_token)
    _run_job((project_id, owner_id), "Build a travel quiz app", f"9c1-{uuid.uuid4().hex[:8]}")

    other_token = await _signup(client, f"other-{uuid.uuid4().hex[:8]}@test.io")
    res = await client.get(f"{API}/studio/projects/{project_id}", headers=_headers(other_token))
    assert res.status_code == 404
    res = await client.get(
        f"{API}/studio/projects/{project_id}/app/versions", headers=_headers(other_token)
    )
    assert res.status_code == 404

    # Service-level: a different project's manifest never contains this project's files.
    other_project = await _create_app_project(client, other_token, "Other app")
    _run_job(
        (other_project["id"], await _owner_id(other_project["id"])),
        "Build a totally different app",
        f"9c1-{uuid.uuid4().hex[:8]}",
    )
    with SessionLocal() as db:
        other_row = db.get(StudioProject, other_project["id"])
        other_files = studio_builder_service.list_app_versions(db, other_row)
        content = studio_builder_service.get_app_file(
            db, other_row, other_files[0].id, "src/App.tsx"
        )["content"]
        assert "totally different app" in content
        assert "travel quiz app" not in content


async def _owner_id(project_id: int) -> int:
    with SessionLocal() as db:
        return db.get(StudioProject, project_id).owner_id


# --- Terminal-job / cancellation design -----------------------------------------
# 9C-1 ships no cancel endpoint (design: cancel = terminate executor workspace +
# finish job cancelled from a running state; see foundation doc). The invariant
# tested here is the one cancellation must preserve: terminal jobs are immutable.


async def test_terminal_app_job_cannot_be_reclaimed(client, teacher_token):
    project_id, owner_id = await _make_project(client, teacher_token)
    finished = _run_job((project_id, owner_id), "Build a travel quiz app", f"9c1-{uuid.uuid4().hex[:8]}")
    assert finished.status == "succeeded"
    with SessionLocal() as db:
        assert studio_job_service._claim_job(db, finished.id, "late-worker") is None
        studio_job_service._finish_job(
            db,
            finished.id,
            "late-worker",
            status_value=studio_job_service.FAILED,
            events=[("error", {"detail": "late", "code": "late"})],
            error_code="late",
            error_message="late",
        )
        db.expire_all()
        job = db.get(StudioJob, finished.id)
        assert job.status == "succeeded"
        assert job.error_code is None


# --- Validation & no-execution guarantees ---------------------------------------


def test_validate_files_rejects_traversal_and_bad_types():
    for bad in ({"../evil.ts": "x"}, {"/abs/path.ts": "x"}, {"src/app.exe": "x"}, {"a/../../b.ts": "x"}):
        with pytest.raises(BuilderError):
            validate_files(bad)
    ok = validate_files({"src/App.tsx": "export default 1;"})
    assert "src/App.tsx" in ok


def test_mock_executor_source_has_no_execution_primitives():
    import pathlib

    root = pathlib.Path(__file__).parent.parent / "app" / "services" / "builder"
    for path in root.glob("*.py"):
        source = path.read_text(encoding="utf-8")
        # Local execution primitives are forbidden everywhere in the package.
        for needle in ("subprocess", "os.system", "Popen(", "eval("):
            assert needle not in source, f"{needle} found in {path.name}"
        # Bare exec( is forbidden outside the sandbox adapter, whose whole
        # purpose is calling exec() on the *remote sandbox* client.
        if path.name != "sandbox_executor.py":
            assert "exec(" not in source, f"exec( found in {path.name}"


def test_mock_executor_build_is_deterministic_and_side_effect_free():
    request = BuildRequest(
        job_id="job-test",
        project_id=1,
        owner_id=1,
        files={
            "index.html": "<html></html>",
            "src/main.tsx": "import App from './App';",
            "src/App.tsx": "export default () => null;",
        },
    )
    executor = MockExecutor()
    first = executor.execute(request)
    second = executor.execute(request)
    assert first.ok and second.ok
    assert first.artifact_key == second.artifact_key  # deterministic artifact


async def test_project_deletion_removes_app_versions(client, teacher_token):
    project_id, owner_id = await _make_project(client, teacher_token)
    _run_job((project_id, owner_id), "Build a travel quiz app", f"9c1-{uuid.uuid4().hex[:8]}")
    with SessionLocal() as db:
        owner = db.get(User, owner_id)
        studio_project_service.delete_project(db, project_id, owner)
        assert db.query(StudioAppVersion).filter_by(project_id=project_id).count() == 0
        assert db.get(StudioProject, project_id) is None
