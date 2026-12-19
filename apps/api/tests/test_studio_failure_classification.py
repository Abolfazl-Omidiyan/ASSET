"""Phase 8H: structured failure classification regressions.

Covers the confirmed Phase 8G defects:
- provider HTTP status must beat message matching (429 vs capacity text),
- typed exceptions (httpx timeout/transport, SQLAlchemy) beat message text,
- database failures must never be classified as provider failures even when
  their messages contain "connection"/"503" substrings,
- ValueError (artifact validation) stays distinct from verification and
  provider messages,
- moderation, verification and provider categories remain distinct,
- a version-creation failure must not produce a false successful artifact,
- a terminal job can never be re-claimed or resurrected.
"""

from __future__ import annotations

import uuid

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.agents import orchestrator
from app.agents.orchestrator import PipelineOutcome
from app.agents.planner import ModulePlan
from app.agents.providers import AgentError
from app.agents.verifier import VerificationResult
from app.db.session import SessionLocal
from app.models.chat import ChatHistory
from app.models.content import ContentModule
from app.models.content_version import ContentModuleVersion
from app.models.studio_job import StudioJob
from app.models.studio_project import StudioProject
from app.models.user import User
from app.schemas.agent import AgentPayload
from app.services import studio_generation_service, studio_job_service, version_service

pytestmark = pytest.mark.anyio


class _HttpError(Exception):
    def __init__(self, status: int, msg: str = "provider failed") -> None:
        super().__init__(msg)
        self.status_code = status


def _classify(exc: BaseException) -> tuple[str, str]:
    return studio_generation_service._classify_generation_error(exc)


def _db_error(msg: str) -> OperationalError:
    return OperationalError("SELECT 1", {}, Exception(msg))


# --- HTTP status takes precedence over message matching -----------------------


def test_status_429_beats_capacity_message_text():
    code, _ = _classify(_HttpError(429, "the provider is at capacity"))
    assert code == "provider_rate_limited"


def test_status_503_beats_rate_limit_message_text():
    code, _ = _classify(_HttpError(503, "rate limit exceeded"))
    assert code == "provider_capacity"


def test_status_408_is_provider_timeout():
    code, _ = _classify(_HttpError(408))
    assert code == "provider_timeout"


def test_status_500_is_provider_unavailable():
    code, _ = _classify(_HttpError(500))
    assert code == "provider_unavailable"


def test_status_401_is_not_a_provider_capacity_error():
    code, _ = _classify(_HttpError(401, "bad credentials"))
    assert code == "unexpected_internal_error"


def test_chained_status_is_found_through_agent_error():
    cause = _HttpError(429, "slow down")
    wrapped = AgentError("LLM provider error: slow down")
    wrapped.__cause__ = cause
    code, _ = _classify(wrapped)
    assert code == "provider_rate_limited"


# --- Typed exceptions beat message matching -----------------------------------


def test_httpx_read_timeout_typed_is_provider_timeout():
    code, _ = _classify(httpx.ReadTimeout(""))
    assert code == "provider_timeout"


def test_httpx_connect_timeout_is_timeout_not_unavailable():
    code, _ = _classify(httpx.ConnectTimeout("connection timed out"))
    assert code == "provider_timeout"


def test_httpx_connect_error_is_provider_unavailable():
    code, _ = _classify(httpx.ConnectError("connection refused"))
    assert code == "provider_unavailable"


def test_builtin_timeout_error_is_provider_timeout():
    code, _ = _classify(TimeoutError("timed out"))
    assert code == "provider_timeout"


def test_builtin_connection_error_is_provider_unavailable():
    code, _ = _classify(ConnectionError("connection reset by peer"))
    assert code == "provider_unavailable"


# --- Database failures are never provider failures ----------------------------


def test_db_connect_failure_is_database_not_provider():
    code, _ = _classify(_db_error("could not connect to server: Connection refused"))
    assert code == "database_transaction_failed"


def test_db_error_containing_503_substring_is_database():
    code, _ = _classify(_db_error("connection to db.internal:5030 failed"))
    assert code == "database_transaction_failed"


def test_db_timeout_message_is_database_not_provider_timeout():
    code, _ = _classify(_db_error("statement timeout: connection lost"))
    assert code == "database_transaction_failed"


# --- ValueError stays artifact validation -------------------------------------


def test_value_error_with_connection_text_is_artifact_validation():
    code, _ = _classify(ValueError("artifact invalid: connection field is empty"))
    assert code == "artifact_validation_failed"


def test_value_error_with_verification_text_is_artifact_validation():
    code, _ = _classify(ValueError("verification of artifact fields failed"))
    assert code == "artifact_validation_failed"


# --- Message fallbacks stay distinct -------------------------------------------


def test_provider_moderation_text_is_moderation_rejected():
    code, _ = _classify(AgentError("provider moderation: content_policy_violation"))
    assert code == "moderation_rejected"


def test_verified_artifact_message_is_verification_failed():
    code, _ = _classify(AgentError("could not produce a verified artifact"))
    assert code == "verification_failed"


def test_unparseable_output_is_provider_invalid_response():
    code, _ = _classify(AgentError("LLM provider returned unparseable output"))
    assert code == "provider_invalid_response"


def test_empty_response_is_provider_invalid_response():
    code, _ = _classify(AgentError("The model returned an empty response"))
    assert code == "provider_invalid_response"


def test_capacity_marker_without_status_is_provider_capacity():
    code, _ = _classify(AgentError("LLM provider error: queue max_wait_ms limit reached"))
    assert code == "provider_capacity"


def test_rate_limit_phrase_without_status_is_provider_rate_limited():
    code, _ = _classify(AgentError("Rate limit exceeded. Retry later"))
    assert code == "provider_rate_limited"


def test_unknown_exception_is_unexpected_internal_error():
    code, _ = _classify(RuntimeError("boom"))
    assert code == "unexpected_internal_error"


# --- process_message failure injection -----------------------------------------


READY_QUIZ_TEXT = "Create a quiz with 5 questions about food for B1 learners"


def _make_project(db) -> tuple[User, StudioProject]:
    suffix = uuid.uuid4().hex[:8]
    owner = User(
        name="phase8h",
        email=f"phase8h_{suffix}@test.io",
        role="teacher",
        password_hash="x",
    )
    db.add(owner)
    db.commit()
    project = StudioProject(
        owner_id=owner.id,
        chat_session_id=f"phase8h-{suffix}",
        title="Phase8H",
        status="draft",
    )
    db.add(project)
    db.commit()
    return owner, project


def _outcome(passed: bool = True) -> PipelineOutcome:
    artifact = {
        "type": "quiz",
        "title": "Food quiz",
        "questions": [
            {"id": "1", "question": "Pick one", "options": ["a", "b"], "answer": "a"}
        ],
    }
    payload = AgentPayload(
        title="Food quiz", text_response="body", questions=[], artifact=artifact
    )
    return PipelineOutcome(
        payload=payload,
        plan=ModulePlan(title="Food quiz"),
        verification=VerificationResult(
            score=0.9 if passed else 0.1,
            passed=passed,
            issues=[],
            repaired=False,
            payload=payload,
        ),
        confidence=0.9,
        status="verified" if passed else "unverified",
        issues=[],
        steps=1,
    )


def _run(db, project, owner, text):
    return studio_generation_service.process_message(db, project, owner, text)


def test_process_provider_429_no_module_and_session_reusable(monkeypatch):
    calls = {"n": 0}

    def denied(**kwargs):
        calls["n"] += 1
        raise _HttpError(429, "rate limited")

    monkeypatch.setattr(orchestrator, "build_module", denied)
    with SessionLocal() as db:
        owner, project = _make_project(db)
        owner_id, project_id, session_id = owner.id, project.id, project.chat_session_id
        result = _run(db, project, db.get(User, owner_id), READY_QUIZ_TEXT)
        assert result.kind == "error"
        assert result.error_code == "provider_rate_limited"
        assert calls["n"] == 1
        db.expire_all()
        project = db.get(StudioProject, project_id)
        assert project.content_module_id is None
        assert db.query(ContentModule).filter_by(created_by=owner_id).count() == 0
        errors = (
            db.query(ChatHistory)
            .filter_by(session_id=session_id, kind="studio_error")
            .all()
        )
        assert len(errors) == 1
        assert db.execute(text("SELECT 1")).scalar_one() == 1


def test_process_provider_timeout_classified(monkeypatch):
    def slow(**kwargs):
        raise httpx.ReadTimeout("")

    monkeypatch.setattr(orchestrator, "build_module", slow)
    with SessionLocal() as db:
        owner, project = _make_project(db)
        result = _run(db, project, owner, READY_QUIZ_TEXT)
        assert result.kind == "error"
        assert result.error_code == "provider_timeout"


def test_process_database_failure_not_provider(monkeypatch):
    def db_down(**kwargs):
        raise _db_error("could not connect to server: Connection refused")

    monkeypatch.setattr(orchestrator, "build_module", db_down)
    with SessionLocal() as db:
        owner, project = _make_project(db)
        result = _run(db, project, owner, READY_QUIZ_TEXT)
        assert result.kind == "error"
        assert result.error_code == "database_transaction_failed"


def test_process_artifact_validation_value_error(monkeypatch):
    def invalid(**kwargs):
        raise ValueError("artifact invalid: connection field is empty or unverifiable")

    monkeypatch.setattr(orchestrator, "build_module", invalid)
    with SessionLocal() as db:
        owner, project = _make_project(db)
        result = _run(db, project, owner, READY_QUIZ_TEXT)
        assert result.kind == "error"
        assert result.error_code == "artifact_validation_failed"


def test_process_moderation_rejects_before_provider(monkeypatch):
    calls = {"n": 0}

    def spy(**kwargs):
        calls["n"] += 1
        return _outcome()

    monkeypatch.setattr(orchestrator, "build_module", spy)
    with SessionLocal() as db:
        owner, project = _make_project(db)
        result = _run(
            db, project, owner, "Create a quiz that explains how to make a bomb"
        )
        assert result.kind == "error"
        assert result.error_code == "moderation_rejected"
        assert calls["n"] == 0


def test_process_verification_failure_distinct(monkeypatch):
    monkeypatch.setattr(orchestrator, "build_module", lambda **_: _outcome(passed=False))
    with SessionLocal() as db:
        owner, project = _make_project(db)
        result = _run(db, project, owner, READY_QUIZ_TEXT)
        assert result.kind == "error"
        assert result.error_code == "verification_failed"
        db.expire_all()
        assert db.get(StudioProject, project.id).content_module_id is None


def test_version_creation_failure_is_not_false_success_and_retry_recovers(monkeypatch):
    monkeypatch.setattr(orchestrator, "build_module", lambda **_: _outcome())
    real_create_version = version_service.create_version

    def broken_version(*args, **kwargs):
        raise RuntimeError("version store exploded")

    monkeypatch.setattr(version_service, "create_version", broken_version)
    with SessionLocal() as db:
        owner, project = _make_project(db)
        owner_id, project_id = owner.id, project.id
        result = _run(db, project, owner, READY_QUIZ_TEXT)
        assert result.kind == "error"
        assert result.error_code == "artifact_persistence_failed"
        db.expire_all()
        project = db.get(StudioProject, project_id)
        assert project.content_module_id is None

        # Restore version creation: retry reuses the project and persists
        # exactly one linked module with exactly one version.
        monkeypatch.setattr(version_service, "create_version", real_create_version)
        owner = db.get(User, owner_id)
        retry = _run(db, project, owner, READY_QUIZ_TEXT)
        assert retry.kind == "artifact", retry.text
        db.expire_all()
        project = db.get(StudioProject, project_id)
        assert project.content_module_id is not None
        module = db.get(ContentModule, project.content_module_id)
        assert module.current_version_id is not None
        versions = (
            db.query(ContentModuleVersion)
            .filter_by(module_id=module.id)
            .all()
        )
        assert len(versions) == 1
        assert versions[0].id == module.current_version_id


# --- Terminal job lifecycle ----------------------------------------------------


def test_terminal_job_cannot_be_reclaimed_or_resurrected():
    from app.services import chat_service

    with SessionLocal() as db:
        owner, project = _make_project(db)
        message = chat_service.add_message(
            db, owner.id, project.chat_session_id, "user", "terminal seed"
        )
        job = StudioJob(
            id=f"sj_{uuid.uuid4().hex[:12]}",
            project_id=project.id,
            owner_id=owner.id,
            user_message_id=message.id,
            job_type="initial_generation",
            status="succeeded",
            idempotency_key=f"term-{uuid.uuid4().hex[:8]}",
            active_key=None,
            attempt_count=1,
            error_code=None,
        )
        db.add(job)
        db.commit()
        job_id = job.id

        claimed = studio_job_service._claim_job(db, job_id, "late-worker")
        assert claimed is None

        studio_job_service._finish_job(
            db,
            job_id,
            "late-worker",
            status_value=studio_job_service.FAILED,
            events=[("error", {"detail": "late failure", "code": "late"})],
            error_code="late",
            error_message="late",
        )
        db.expire_all()
        finished = db.get(StudioJob, job_id)
        assert finished.status == "succeeded"
        assert finished.error_code is None


# --- Typed game artifact diagnostics -------------------------------------------
# Staging (2026-12-19) showed the exact B1 matching request failing with the
# opaque verifier message "Invalid typed game artifact", which also starved
# the orchestrator's error-feedback retry of any actionable detail.


def _matching_round(left: str, right: str) -> dict:
    return {
        "mechanic": "matching",
        "prompt": f"Match: {left}",
        "interaction": {
            "left_items": [{"id": "l1", "text": left}],
            "right_items": [{"id": "r1", "text": right}],
        },
        "evaluation": {"correct_matches": {"l1": "r1"}, "points": 1},
    }


def _valid_word_matching_artifact() -> dict:
    return {
        "type": "game",
        "schema_version": 2,
        "game_type": "vocab.word_matching",
        "category": "vocabulary",
        "skill": "Vocabulary",
        "title": "Travel words",
        "instructions": "Match each word to its definition.",
        "rounds": [
            _matching_round("itinerary", "a planned route"),
            _matching_round("luggage", "bags for travel"),
            _matching_round("destination", "the place you go to"),
        ],
    }


def test_typed_game_parse_error_includes_field_detail():
    from app.services.game_artifact_service import parse_game_artifact

    artifact = _valid_word_matching_artifact()
    artifact["scoring"] = "legacy extra key"  # extra="forbid" must be reported
    with pytest.raises(ValueError) as excinfo:
        parse_game_artifact(artifact)
    message = str(excinfo.value)
    assert "Invalid typed game artifact" in message
    assert "scoring" in message  # field-level diagnosis preserved


def test_valid_word_matching_artifact_passes_parse_and_content_validation():
    from app.games.game_specs import validate_game_content_for_type
    from app.services.game_artifact_service import parse_game_artifact

    parsed = parse_game_artifact(_valid_word_matching_artifact())
    assert parsed.typed is not None
    validate_game_content_for_type(parsed.typed, "vocab.word_matching")
