"""Phase 9C-3: real builder implementation tests (sandbox adapter + agent).

Deterministic: the Render SDK client is faked at the executor boundary and
the provider is faked at the agent's complete_fn boundary. No sandbox is
provisioned and no provider is contacted by this suite.
"""

from __future__ import annotations

import os
import sys
import types
from dataclasses import dataclass

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.studio_app import StudioAppVersion
from app.models.studio_job import StudioJob
from app.models.studio_project import StudioProject
from app.models.user import User
from app.services import studio_job_service
from app.services.builder import service as builder_service
from app.services.builder.agent import BuilderAgent
from app.services.builder.executor import get_executor
from app.services.builder.mock_executor import MockExecutor
from app.services.builder.sandbox_executor import SandboxExecutor
from app.services.builder.storage import LocalDirArtifactStore
from app.services.builder.types import BuilderError, BuildRequest
from tests.test_studio_builder_github import finalize_test_job

pytestmark = pytest.mark.anyio


# --- fake Render sandbox client -------------------------------------------------


@dataclass
class _FakePolicy:
    type: str = "allow-list"
    rules: list | None = None


@dataclass
class _FakeRule:
    domain: str = ""


class _FakeSandbox:
    def __init__(self, sid):
        self.id = sid
        self.status = "running"


class FakeSandboxes:
    def __init__(self, build_ok: bool = True):
        self.created: dict | None = None
        self.exec_cmds: list[str] = []
        self.terminated: list[str] = []
        self.uploads: list[tuple] = []
        self.build_ok = build_ok

    def create(self, **kwargs):
        self.created = kwargs
        return _FakeSandbox("sbx-test123")

    def exec(self, sid, cmd):
        self.exec_cmds.append(cmd)
        if "npm ci" in cmd:
            yield types.SimpleNamespace(data="added 28 packages", exit_code=None)
            yield types.SimpleNamespace(data="", exit_code=0)
        elif "npm run build" in cmd:
            if self.build_ok:
                yield types.SimpleNamespace(data="built in 1s", exit_code=None)
                yield types.SimpleNamespace(data="", exit_code=0)
            else:
                yield types.SimpleNamespace(data="error TS2304: Cannot find name", exit_code=None)
                yield types.SimpleNamespace(data="", exit_code=1)
        elif "dist/index.html" in cmd:
            yield types.SimpleNamespace(data="IDX_OK JS_OK", exit_code=None)
            yield types.SimpleNamespace(data="", exit_code=0)
        else:
            yield types.SimpleNamespace(data="ok", exit_code=None)
            yield types.SimpleNamespace(data="", exit_code=0)

    def copy_to(self, sid, local, remote):
        self.uploads.append((local, remote))

    def copy_from(self, sid, remote, local):
        os.makedirs(local, exist_ok=True)
        with open(os.path.join(local, "index.html"), "w") as fh:
            fh.write("<html>built</html>")
        os.makedirs(os.path.join(local, "assets"), exist_ok=True)
        with open(os.path.join(local, "assets", "index.js"), "w") as fh:
            fh.write("// bundle")
        return local

    def terminate(self, sid):
        self.terminated.append(sid)

    def suspend(self, sid):
        pass

    def from_id(self, sid):
        return _FakeSandbox(sid)


@pytest.fixture
def fake_render_sandbox_module(monkeypatch):
    module = types.ModuleType("render.sandbox")
    module.NetworkPolicy = _FakePolicy
    module.EgressRule = _FakeRule
    monkeypatch.setitem(sys.modules, "render.sandbox", module)
    return module


def _minimal_files() -> dict[str, str]:
    return {
        "index.html": "<html><body></body></html>",
        "src/main.tsx": "import App from './App';",
        "src/App.tsx": "export default () => null;",
    }


# --- SandboxExecutor lifecycle ----------------------------------------------------


def test_sandbox_executor_success_lifecycle(fake_render_sandbox_module):
    fake = FakeSandboxes(build_ok=True)
    executor = SandboxExecutor(client=fake)
    outcome = executor.execute(
        BuildRequest(job_id="j1", project_id=1, owner_id=1, files=_minimal_files())
    )
    assert outcome.ok, outcome.errors
    assert outcome.artifact_key and outcome.artifact_bytes
    assert fake.terminated == ["sbx-test123"]
    policy = fake.created["network_policy"]
    assert policy.type == "allow-list"
    assert [r.domain for r in policy.rules] == ["registry.npmjs.org"]
    assert fake.created["plan"] == "1c-2g"
    assert any("npm ci --ignore-scripts" in c for c in fake.exec_cmds)
    assert any("npm run build" in c for c in fake.exec_cmds)


def test_sandbox_executor_build_failure_terminates(fake_render_sandbox_module):
    fake = FakeSandboxes(build_ok=False)
    executor = SandboxExecutor(client=fake)
    outcome = executor.execute(
        BuildRequest(job_id="j2", project_id=1, owner_id=1, files=_minimal_files())
    )
    assert not outcome.ok
    assert outcome.error_code == "build_failed"
    assert fake.terminated == ["sbx-test123"]  # cleanup even on failure


def test_sandbox_gate_fails_closed_when_disabled(monkeypatch):
    monkeypatch.setattr(settings, "studio_builder_executor", "sandbox", raising=False)
    monkeypatch.setattr(settings, "studio_builder_sandbox_enabled", False, raising=False)
    with pytest.raises(BuilderError) as excinfo:
        get_executor()
    assert excinfo.value.code == "builder_unavailable"

    monkeypatch.setattr(settings, "studio_builder_sandbox_enabled", True, raising=False)
    # Enabled: construction is lazy (no client/SDK touched), so this is safe anywhere.
    executor = get_executor()
    assert isinstance(executor, SandboxExecutor)


def test_sandbox_preview_ref_never_exposes_port_url(fake_render_sandbox_module):
    executor = SandboxExecutor(client=FakeSandboxes())
    ref = executor.publish_preview(7, 3, "abc123")
    assert ref == "preview://projects/7/versions/3"
    assert "onrender.run" not in ref


# --- Agent tool loop ---------------------------------------------------------------


def _scripted(responses):
    state = {"i": 0}

    def complete(messages, tools):
        resp = responses[min(state["i"], len(responses) - 1)]
        state["i"] += 1
        if isinstance(resp, Exception):
            raise resp
        return resp

    return complete


def _call(name, args):
    return {"content": None, "tool_calls": [{"name": name, "args": args}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 50}}


def test_agent_create_build_finish_preserves_unrelated_files():
    base = {**_minimal_files(), "src/keep.txt": "keep-me"}
    responses = [
        _call("write_file", {"path": "src/App.tsx", "content": "export default () => <p>Quiz</p>;"}),
        _call("run_build", {}),
        _call("finish", {"summary": "done"}),
    ]
    agent = BuilderAgent(complete_fn=_scripted(responses), executor=MockExecutor())
    result = agent.run(base_files=base, user_text="Build a quiz app", job_id="j", project_id=1, owner_id=1)
    assert result.files["src/keep.txt"] == "keep-me"
    assert "Quiz" in result.files["src/App.tsx"]
    assert result.final_build is not None and result.final_build.ok
    assert result.builds == 1


def test_agent_repairs_after_build_failure():
    base = _minimal_files()
    responses = [
        _call("write_file", {"path": "src/App.tsx", "content": "export default () => BROKEN; // BUILD_FAIL"}),
        _call("run_build", {}),
        _call("edit_file", {"path": "src/App.tsx", "old_text": "BROKEN; // BUILD_FAIL", "new_text": "null;"}),
        _call("run_build", {}),
        _call("finish", {"summary": "repaired"}),
    ]
    agent = BuilderAgent(complete_fn=_scripted(responses), executor=MockExecutor())
    result = agent.run(base_files=base, user_text="Build it", job_id="j", project_id=1, owner_id=1)
    assert result.builds == 2
    assert result.final_build is not None and result.final_build.ok
    assert "BROKEN" not in result.files["src/App.tsx"]


def test_agent_step_cap_terminates():
    responses = [_call("run_build", {})]
    agent = BuilderAgent(complete_fn=_scripted(responses), executor=MockExecutor(), max_steps=3, max_builds=10)
    with pytest.raises(BuilderError) as excinfo:
        agent.run(base_files=_minimal_files(), user_text="loop", job_id="j", project_id=1, owner_id=1)
    assert excinfo.value.code == "build_failed"


def test_agent_malformed_responses_are_bounded():
    def empty(messages, tools):
        return {"content": "I will now think about files...", "tool_calls": [], "usage": {}}

    agent = BuilderAgent(complete_fn=empty, executor=MockExecutor())
    with pytest.raises(BuilderError) as excinfo:
        agent.run(base_files=_minimal_files(), user_text="x", job_id="j", project_id=1, owner_id=1)
    assert excinfo.value.code == "provider_invalid_response"


def test_agent_json_fallback_when_native_tools_unavailable():
    responses = [
        RuntimeError("tools not supported by this model"),
        {"content": '{"tool": "write_file", "args": {"path": "src/App.tsx", "content": "export default () => <p>Hi</p>;"}}',
         "tool_calls": [], "usage": {"prompt_tokens": 10, "completion_tokens": 5}},
        {"content": '{"tool": "run_build", "args": {}}', "tool_calls": [], "usage": {}},
        {"content": '{"tool": "finish", "args": {"summary": "ok"}}', "tool_calls": [], "usage": {}},
    ]
    agent = BuilderAgent(complete_fn=_scripted(responses), executor=MockExecutor())
    result = agent.run(base_files=_minimal_files(), user_text="Build a greeting app", job_id="j", project_id=1, owner_id=1)
    assert "Hi" in result.files["src/App.tsx"]
    assert result.final_build is not None and result.final_build.ok


# --- Service integration + storage -------------------------------------------------


def _make_project(db, *, kind="app"):
    owner = User(name="builder owner", email=f"builder-{os.urandom(4).hex()}@test.io",
                 role="teacher", password_hash="x")
    db.add(owner)
    db.commit()
    project = StudioProject(
        owner_id=owner.id,
        chat_session_id=f"builder-{os.urandom(6).hex()}",
        title="Builder test",
        status="draft",
        kind=kind,
    )
    db.add(project)
    db.commit()
    return owner, project


def _make_job(db, project, owner, text):
    from app.services import chat_service

    message = chat_service.add_message(db, owner.id, project.chat_session_id, "user", text, commit=False)
    job = StudioJob(
        id=f"sj_{os.urandom(10).hex()}",
        project_id=project.id,
        owner_id=owner.id,
        user_message_id=message.id,
        job_type="app_create" if project.current_app_version_id is None else "app_edit",
        status="queued",
        idempotency_key=f"9c3-{os.urandom(4).hex()}",
        active_key=project.id,
        base_version_id=project.current_app_version_id,
        attempt_count=0,
    )
    db.add(job)
    db.commit()
    return job


def test_service_agent_failure_creates_no_version(tmp_path):
    with SessionLocal() as db:
        owner, project = _make_project(db)

        class FailingAgent:
            def run(self, **kwargs):
                raise BuilderError("build_failed", "nope")

        job = _make_job(db, project, owner, "Build something broken")
        outcome = builder_service.execute_app_job(
            db, job, project, owner, "Build something broken", agent=FailingAgent()
        )
        assert outcome.kind == "error"
        assert outcome.error_code == "build_failed"
        db.expire_all()
        assert db.scalar(select(StudioAppVersion).where(StudioAppVersion.project_id == project.id)) is None
        assert db.get(StudioProject, project.id).current_app_version_id is None


# --- T1: LLM-agent create seeded with the validated starter project ----------------

_FLASHCARD_TSX = '''
import "./index.css";
import { useState } from "react";

const CARDS = [
  { word: "itinerary", meaning: "a travel plan with dates and places" },
  { word: "luggage", meaning: "the bags you take on a trip" },
  { word: "passport", meaning: "an official identity document for travel abroad" },
];

export default function App() {
  const [index, setIndex] = useState(0);
  const [flipped, setFlipped] = useState(false);
  const [known, setKnown] = useState(0);
  const card = CARDS[index % CARDS.length];
  return (
    <main style={{ fontFamily: "system-ui", padding: 16 }}>
      <h1>Travel Flashcards</h1>
      <p>Card {index + 1} · Known: {known}</p>
      <button onClick={() => setFlipped(!flipped)}>
        {flipped ? card.meaning : card.word}
      </button>
      <button onClick={() => { setKnown(known + 1); setIndex(index + 1); setFlipped(false); }}>
        I know this word
      </button>
      <button onClick={() => { setIndex(index + 1); setFlipped(false); }}>
        Next card
      </button>
    </main>
  );
}
'''


def test_llm_create_seeded_starter_produces_request_specific_app():
    # T1: scripted fake provider + mock executor. On create the agent must be
    # seeded with the validated starter files and produce meaningful,
    # request-specific changes (a flashcard game, not the starter matching
    # game with a new title), while toolchain files stay byte-identical.
    responses = [
        _call("write_file", {"path": "src/App.tsx", "content": _FLASHCARD_TSX}),
        _call("run_build", {}),
        _call("finish", {"summary": "flashcard flip game built"}),
    ]
    agent = BuilderAgent(complete_fn=_scripted(responses), executor=MockExecutor())
    prompt = "Create a B1 travel flashcard flip game"
    with SessionLocal() as db:
        owner, project = _make_project(db)
        job = _make_job(db, project, owner, prompt)
        outcome = builder_service.execute_app_job(db, job, project, owner, prompt, agent=agent)
        assert outcome.kind == "artifact", outcome.error_code
        assert outcome.version_id is not None
        finalize_test_job(db, job)

        db.expire_all()
        version = db.get(StudioAppVersion, outcome.version_id)
        files = builder_service._load_version_files(db, version)
        starter = builder_service.template_files(prompt)

        # Meaningful change: flashcard mechanics present, starter matching
        # mechanics gone, content differs far beyond a title.
        assert "flipped" in files["src/App.tsx"]
        assert "Travel Flashcards" in files["src/App.tsx"]
        assert "pickDef" not in files["src/App.tsx"]
        assert files["src/App.tsx"] != starter["src/App.tsx"]

        # Starter toolchain preserved exactly; dependency policy passes.
        assert files["package.json"] == starter["package.json"]
        assert files["package-lock.json"] == starter["package-lock.json"]
        builder_service.validate_dependency_policy(files)

        # Preview pipeline compatibility: signed URL serves the artifact.
        minted = builder_service.mint_app_preview_url(db, project, version.id)
        from urllib.parse import parse_qs, urlparse

        q = parse_qs(urlparse(minted["url"]).query)
        data, _media = builder_service.read_app_preview_file(
            db, project.id, version.id, "", int(q["exp"][0]), q["t"][0]
        )
        assert b"mock-build" in data


def test_llm_create_evil_dependency_rejected_no_version():
    # The agent writes a URL dependency spec; run_build must reject it via
    # the dependency policy, finish must never succeed, and no version may
    # be persisted (last-good state untouched — here: still no version).
    import json as _json

    evil_pkg = _json.loads(builder_service.template_files("x")["package.json"])
    evil_pkg["dependencies"]["react"] = "https://evil.example/react.tgz"
    responses = [
        _call("write_file", {"path": "package.json", "content": _json.dumps(evil_pkg)}),
        _call("run_build", {}),
        _call("finish", {"summary": "done anyway"}),
    ]
    agent = BuilderAgent(complete_fn=_scripted(responses), executor=MockExecutor())
    prompt = "Create a B1 travel flashcard flip game"
    with SessionLocal() as db:
        owner, project = _make_project(db)
        job = _make_job(db, project, owner, prompt)
        outcome = builder_service.execute_app_job(db, job, project, owner, prompt, agent=agent)
        assert outcome.kind == "error"
        db.expire_all()
        assert db.scalar(select(StudioAppVersion).where(StudioAppVersion.project_id == project.id)) is None
        assert db.get(StudioProject, project.id).current_app_version_id is None


def test_provider_failure_leaves_project_state_consistent():
    def boom(messages, tools):
        raise RuntimeError("provider down")

    agent = BuilderAgent(complete_fn=boom, executor=MockExecutor())
    prompt = "Create a B1 travel flashcard flip game"
    with SessionLocal() as db:
        owner, project = _make_project(db)
        job = _make_job(db, project, owner, prompt)
        outcome = builder_service.execute_app_job(db, job, project, owner, prompt, agent=agent)
        assert outcome.kind == "error"
        assert outcome.error_code == "builder_unavailable"
        db.expire_all()
        assert db.scalar(select(StudioAppVersion).where(StudioAppVersion.project_id == project.id)) is None
        assert db.get(StudioProject, project.id).current_app_version_id is None


def test_service_agent_success_persists_version_and_artifact(tmp_path):
    store = LocalDirArtifactStore(str(tmp_path))

    class OkAgent:
        def run(self, *, base_files, user_text, job_id, project_id, owner_id):
            from app.services.builder.agent import AgentResult

            files = dict(base_files) or builder_service.template_files(user_text)
            files["src/App.tsx"] = "export default () => <p>Agent made this</p>;"
            outcome = MockExecutor().execute(
                BuildRequest(job_id=job_id, project_id=project_id, owner_id=owner_id, files=files)
            )
            assert outcome.ok
            return AgentResult(files=files, summary="ok", final_build=outcome,
                                 build_manifest_hash=None)

    with SessionLocal() as db:
        owner, project = _make_project(db)
        job = _make_job(db, project, owner, "Build a greeting app")
        outcome = builder_service.execute_app_job(
            db, job, project, owner, "Build a greeting app",
            agent=OkAgent(), artifact_store=store,
        )
        assert outcome.kind == "artifact", outcome.error_code
        assert outcome.version_number == 1
        finalize_test_job(db, job)
        db.expire_all()
        version = db.get(StudioAppVersion, outcome.version_id)
        assert version.artifact_key == outcome.artifact_key
        assert store.get(version.artifact_key) is not None  # bytes actually stored


def test_artifact_store_roundtrip_and_dedup(tmp_path):
    store = LocalDirArtifactStore(str(tmp_path))
    k1 = store.put(b"bundle-bytes")
    k2 = store.put(b"bundle-bytes")
    assert k1 == k2
    assert store.get(k1) == b"bundle-bytes"
    assert store.get("0" * 64) is None


# --- Cancellation -------------------------------------------------------------------


def test_cancel_queued_job_only():
    with SessionLocal() as db:
        owner, project = _make_project(db)
        job = _make_job(db, project, owner, "Build later")
        cancelled = studio_job_service.cancel_job(db, job.id, owner)
        assert cancelled.status == "cancelled"
        assert cancelled.active_key is None
        # A cancelled job can never be claimed (no resurrection).
        assert studio_job_service._claim_job(db, job.id, "worker-x") is None
        # Terminal jobs refuse cancellation.
        with pytest.raises(HTTPException) as excinfo:
            studio_job_service.cancel_job(db, job.id, owner)
        assert excinfo.value.status_code == 409


def test_cancel_running_or_terminal_job_conflicts():
    with SessionLocal() as db:
        owner, project = _make_project(db)
        job = _make_job(db, project, owner, "Build now")
        job.status = "running"
        db.commit()
        with pytest.raises(HTTPException) as excinfo:
            studio_job_service.cancel_job(db, job.id, owner)
        assert excinfo.value.status_code == 409


# --- 9C-3A review fixes ------------------------------------------------------------


def test_cross_owner_identical_blob_is_readable_by_second_owner():
    """Blobs dedupe globally by hash; a second owner whose version references
    a blob first stored by another owner must still be able to read it
    (identical hash ⇒ identical bytes)."""
    with SessionLocal() as db:
        owner_a, project_a = _make_project(db)
        job_a = _make_job(db, project_a, owner_a, "Build a travel quiz app")
        out_a = builder_service.execute_app_job(db, job_a, project_a, owner_a, "Build a travel quiz app")
        assert out_a.kind == "artifact"
        finalize_test_job(db, job_a)

        owner_b, project_b = _make_project(db)
        job_b = _make_job(db, project_b, owner_b, "Build a travel quiz app")
        out_b = builder_service.execute_app_job(db, job_b, project_b, owner_b, "Build a travel quiz app")
        assert out_b.kind == "artifact"
        finalize_test_job(db, job_b)

        db.expire_all()
        pkg = builder_service.get_app_file(db, project_b, out_b.version_id, "package.json")
        assert "react" in pkg["content"]


def test_recovery_preview_survives_executor_unavailable(monkeypatch):
    def _raise():
        raise BuilderError("builder_unavailable", "down")

    monkeypatch.setattr(builder_service, "get_executor", _raise)
    with SessionLocal() as db:
        owner, project = _make_project(db)
        job = _make_job(db, project, owner, "Build recovered app")
        version = StudioAppVersion(
            project_id=project.id,
            version_number=1,
            manifest_json="{}",
            template_version="vite-react-ts-1",
            artifact_key="deadbeef",
            build_status="succeeded",
            description=f"builder:{job.id}: created app",
            created_by=owner.id,
        )
        db.add(version)
        db.commit()
        outcome = builder_service.execute_app_job(db, job, project, owner, "Build recovered app")
        assert outcome.kind == "artifact"
        finalize_test_job(db, job)
        assert outcome.version_id == version.id
        assert outcome.preview_ref == f"preview://projects/{project.id}/versions/1"


def test_agent_token_accounting_splits_prompt_and_completion():
    responses = [
        _call("write_file", {"path": "src/App.tsx", "content": "export default () => null;"}),
        _call("run_build", {}),
        _call("finish", {"summary": "ok"}),
    ]
    agent = BuilderAgent(complete_fn=_scripted(responses), executor=MockExecutor())
    result = agent.run(base_files=_minimal_files(), user_text="x", job_id="j", project_id=1, owner_id=1)
    assert result.prompt_tokens == 300
    assert result.completion_tokens == 150
