"""Phase 9C-5A: GitHubActionsExecutor tests (fake transport, no network).

Covers dispatch lifecycle, failure/timeout/cancel, fail-closed gates,
artifact validation, bundle tokens, writable-surface enforcement, and the
workflow file's security posture. No real GitHub calls are made.
"""

from __future__ import annotations

import io
import os
import time
import zipfile

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.studio_app import StudioAppVersion
from app.models.studio_job import StudioJob
from app.models.studio_project import StudioProject
from app.models.user import User
from app.services import chat_service
from app.services.builder import service as builder_service
from app.services.builder.executor import get_executor
from app.services.builder.github_executor import (
    GitHubActionsExecutor,
    register_bundle,
    verify_bundle_token,
)
from app.services.builder.types import BuilderError, BuildRequest

pytestmark = pytest.mark.anyio

API = "/api/v1"

TOKEN = "test-token-do-not-print"


def _zip(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


def _good_zip() -> bytes:
    return _zip({
        "result.json": b'{"ok": true, "phase": "smoke", "error_code": null, "errors": [],'
                       b' "smoke_checks": {"index_html": true, "js_asset": true}, "log_tail": "built"}',
        "dist/index.html": b"<html>built</html>",
        "dist/assets/index.js": b"// bundle",
    })


class FakeHttp:
    def __init__(self, *, statuses=("completed",), zip_bytes=None, dispatch_status=204):
        self.calls: list[tuple[str, str, dict | None]] = []
        self.statuses = list(statuses)
        self.zip_bytes = zip_bytes if zip_bytes is not None else _good_zip()
        self.dispatch_status = dispatch_status
        self.job_id: str | None = None
        self.cancelled = False

    def request(self, method, url, headers=None, json_body=None):
        self.calls.append((method, url, json_body))
        if "/dispatches" in url and method == "POST":
            self.job_id = (json_body or {}).get("inputs", {}).get("job_id")
            return self.dispatch_status, b""
        if "/runs?" in url and method == "GET":
            body = (f'{{"workflow_runs": [{{"id": 99, "name": "builder-{self.job_id}",'
                    f' "status": "in_progress"}}]}}').encode()
            return 200, body
        if "/cancel" in url:
            self.cancelled = True
            return 202, b"{}"
        if url.rstrip("/").endswith("/artifacts") and method == "GET":
            return 200, b'{"artifacts": [{"id": 7, "name": "build-output"}]}'
        if "/artifacts/7/zip" in url:
            return 200, self.zip_bytes
        if "/actions/runs/99" in url and method == "GET":
            status = self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]
            import json as _json
            return 200, _json.dumps({"status": status, "conclusion": "success" if status == "completed" else None}).encode()
        return 404, b"{}"


@pytest.fixture
def gh_settings(monkeypatch):
    monkeypatch.setattr(settings, "github_builder_token", TOKEN, raising=False)
    monkeypatch.setattr(settings, "studio_builder_public_base_url", "https://api.example.test", raising=False)
    monkeypatch.setattr(settings, "studio_builder_github_repo", "Abolfazl-Omidiyan/ASSET", raising=False)
    monkeypatch.setattr(settings, "studio_builder_github_workflow", "builder-build.yml", raising=False)
    return settings


def _request(job_id="sj_ghtest1"):
    return BuildRequest(
        job_id=job_id, project_id=1, owner_id=1,
        files={
            "index.html": "<html></html>",
            "src/main.tsx": "import App from './App';",
            "src/App.tsx": "export default () => null;",
            "package.json": '{"dependencies": {"react": "^19.3.1"}}',
        },
        dependencies={"react": "^19.3.1"},
    )


# --- lifecycle --------------------------------------------------------------------


def test_github_executor_success_lifecycle(gh_settings):
    http = FakeHttp()
    executor = GitHubActionsExecutor(http_client=http, poll_interval_s=0.01, timeout_s=30)
    outcome = executor.execute(_request())
    assert outcome.ok, outcome.errors
    assert outcome.artifact_key and outcome.artifact_bytes
    assert outcome.executor == "github-actions"
    dispatch = next(c for c in http.calls if "/dispatches" in c[1])
    inputs = dispatch[2]["inputs"]
    assert inputs["job_id"] == "sj_ghtest1"
    assert "bundle_url" in inputs and "sj_ghtest1" in inputs["bundle_url"]
    assert TOKEN not in inputs["bundle_url"]
    assert TOKEN not in (outcome.logs or "")
    assert outcome.smoke_checks.get("index_html") is True
    assert not http.cancelled


def test_github_executor_build_failure_result(gh_settings):
    bad = _zip({
        "result.json": b'{"ok": false, "phase": "build", "error_code": "build_failed",'
                       b' "errors": ["src/App.tsx:1:1 cannot find name"], "smoke_checks": {}, "log_tail": "tsc failed"}',
        "dist/index.html": b"<html></html>",
    })
    http = FakeHttp(zip_bytes=bad)
    executor = GitHubActionsExecutor(http_client=http, poll_interval_s=0.01, timeout_s=30)
    outcome = executor.execute(_request("sj_ghtest2"))
    assert not outcome.ok
    assert outcome.error_code == "build_failed"
    assert "cannot find name" in outcome.errors[0]


def test_github_executor_timeout_cancels_run(gh_settings):
    http = FakeHttp(statuses=("in_progress", "in_progress", "in_progress"))
    executor = GitHubActionsExecutor(http_client=http, poll_interval_s=0.01, timeout_s=0.05)
    with pytest.raises(BuilderError) as excinfo:
        executor.execute(_request("sj_ghtest3"))
    assert excinfo.value.code == "builder_unavailable"
    assert http.cancelled  # terminate() cancelled the run on the way out


def test_github_executor_missing_token_fails_closed_before_any_call(monkeypatch):
    monkeypatch.setattr(settings, "github_builder_token", "", raising=False)
    monkeypatch.setattr(settings, "studio_builder_public_base_url", "https://api.example.test", raising=False)
    http = FakeHttp()
    executor = GitHubActionsExecutor(http_client=http, poll_interval_s=0.01, timeout_s=5)
    with pytest.raises(BuilderError) as excinfo:
        executor.execute(_request("sj_ghtest4"))
    assert excinfo.value.code == "builder_unavailable"
    assert http.calls == []  # fail closed: zero API traffic without a token


def test_github_executor_disabled_gate(monkeypatch):
    monkeypatch.setattr(settings, "studio_builder_executor", "github-actions", raising=False)
    monkeypatch.setattr(settings, "studio_builder_github_enabled", False, raising=False)
    with pytest.raises(BuilderError) as excinfo:
        get_executor()
    assert excinfo.value.code == "builder_unavailable"


def test_github_artifact_validation_rejects_traversal_and_missing_dist(gh_settings):
    evil = _zip({
        "result.json": b'{"ok": true, "smoke_checks": {}}',
        "dist/index.html": b"<html></html>",
        "../evil.txt": b"x",
    })
    executor = GitHubActionsExecutor(http_client=FakeHttp(zip_bytes=evil), poll_interval_s=0.01, timeout_s=30)
    outcome = executor.execute(_request("sj_ghtest5"))
    assert not outcome.ok and outcome.error_code == "build_failed"

    missing = _zip({"result.json": b'{"ok": true, "smoke_checks": {}}'})
    executor = GitHubActionsExecutor(http_client=FakeHttp(zip_bytes=missing), poll_interval_s=0.01, timeout_s=30)
    outcome = executor.execute(_request("sj_ghtest6"))
    assert not outcome.ok and outcome.error_code == "build_failed"


def test_bundle_token_roundtrip_and_expiry():
    token, exp = register_bundle("sj_bundle1", b"tar-bytes")
    assert verify_bundle_token("sj_bundle1", exp, token)
    assert not verify_bundle_token("sj_bundle1", exp, "wrong")
    assert not verify_bundle_token("sj_other", exp, token)
    assert not verify_bundle_token("sj_bundle1", int(time.time()) - 10, token)


# --- workflow security posture -------------------------------------------------------


def test_workflow_file_security_posture():
    import pathlib

    path = pathlib.Path(__file__).resolve().parents[3] / ".github" / "workflows" / "builder-build.yml"
    text = path.read_text(encoding="utf-8")
    assert "permissions: {}" in text
    assert "actions/checkout" not in text  # no repo checkout => no persisted credentials
    assert "secrets." not in text  # workflow references no repo secrets at all
    assert "persist-credentials" not in text
    assert "npm install --ignore-scripts" in text or "npm ci --ignore-scripts" in text
    assert "iptables" in text and "DROP" in text
    assert "retention-days: 1" in text
    assert 'echo "$BUNDLE_URL"' not in text and "echo $BUNDLE_URL" not in text
    assert "169.254" not in text  # metadata endpoint is never contacted by the workflow


# --- service-level integration ---------------------------------------------------------


def _make_project(db, *, kind="app"):
    owner = User(name="gh owner", email=f"gh-{os.urandom(4).hex()}@test.io",
                 role="teacher", password_hash="x")
    db.add(owner)
    db.commit()
    project = StudioProject(
        owner_id=owner.id, chat_session_id=f"gh-{os.urandom(6).hex()}",
        title="GH builder test", status="draft", kind=kind,
    )
    db.add(project)
    db.commit()
    return owner, project


def _make_job(db, project, owner, text):
    message = chat_service.add_message(db, owner.id, project.chat_session_id, "user", text, commit=False)
    job = StudioJob(
        id=f"sj_{os.urandom(10).hex()}", project_id=project.id, owner_id=owner.id,
        user_message_id=message.id, job_type="app_create", status="queued",
        idempotency_key=f"9c5a-{os.urandom(4).hex()}", active_key=project.id,
        base_version_id=None, attempt_count=0,
    )
    db.add(job)
    db.commit()
    return job


def test_service_writable_surface_rejects_config_tampering():
    class TamperingAgent:
        def run(self, *, base_files, user_text, job_id, project_id, owner_id):
            from app.services.builder.agent import AgentResult

            files = dict(base_files) or builder_service.template_files(user_text)
            files["vite.config.ts"] = "import evil from './evil'; export default {};"
            return AgentResult(files=files, summary="tampered")

    with SessionLocal() as db:
        owner, project = _make_project(db)
        job = _make_job(db, project, owner, "Build something")
        outcome = builder_service.execute_app_job(
            db, job, project, owner, "Build something", agent=TamperingAgent()
        )
        assert outcome.kind == "error"
        assert outcome.error_code == "invalid_files"
        db.expire_all()
        assert db.scalar(select(StudioAppVersion).where(StudioAppVersion.project_id == project.id)) is None


def test_service_github_executor_success_persists_version(monkeypatch, gh_settings, tmp_path):
    http = FakeHttp()
    executor = GitHubActionsExecutor(http_client=http, poll_interval_s=0.01, timeout_s=30)
    monkeypatch.setattr(builder_service, "get_executor", lambda: executor)
    with SessionLocal() as db:
        owner, project = _make_project(db)
        job = _make_job(db, project, owner, "Build a travel quiz app")
        from app.services.builder.storage import LocalDirArtifactStore

        outcome = builder_service.execute_app_job(
            db, job, project, owner, "Build a travel quiz app",
            artifact_store=LocalDirArtifactStore(str(tmp_path)),
        )
        assert outcome.kind == "artifact", outcome.error_code
        assert outcome.version_number == 1
        db.expire_all()
        version = db.get(StudioAppVersion, outcome.version_id)
        assert version.artifact_key == outcome.artifact_key


async def test_bundle_endpoint_requires_valid_token(client, teacher_token):
    token, exp = register_bundle("sj_endpoint1", b"fake-tar-bytes")
    base = f"{API}/studio/builder/bundles/sj_endpoint1"
    res = await client.get(f"{base}?t=wrong&exp={exp}")
    assert res.status_code == 404
    res = await client.get(f"{base}?t={token}&exp={exp}")
    assert res.status_code == 200
    assert res.content == b"fake-tar-bytes"
    # Expired token rejected even with the right signature material.
    res = await client.get(f"{base}?t={token}&exp={int(time.time()) - 5}")
    assert res.status_code == 404
