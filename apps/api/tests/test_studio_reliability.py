"""Phase 6F: Studio failure-path reliability.

Covers the production ROLLBACK protocol desynchronization
(``received 2 results from command 'ROLLBACK'``): a provider failure must
keep its own error, a desynchronized connection must never return to the
pool, and the next request must work.
"""

from __future__ import annotations

import logging

import pytest
from sqlalchemy import text
from sqlalchemy.exc import InternalError

from app.agents import orchestrator, planner
from app.agents.providers import AgentError
from app.core.config import settings
from app.db.session import SessionLocal, safe_rollback
from app.models.studio_project import StudioProject
from app.models.user import User
from app.schemas.requirements import GenerationBrief
from app.services import chat_service, studio_generation_service

pytestmark = pytest.mark.anyio


def _desync_error() -> InternalError:
    return InternalError(
        "received 2 results from command 'ROLLBACK'", None, Exception("protocol")
    )


def test_safe_rollback_invalidates_a_desynchronized_connection(monkeypatch):
    with SessionLocal() as db:
        invalidated: list[int] = []

        def broken_rollback():
            raise _desync_error()

        monkeypatch.setattr(db, "rollback", broken_rollback)
        monkeypatch.setattr(db, "invalidate", lambda: invalidated.append(1))
        safe_rollback(db)  # must not raise
        assert invalidated == [1]


def test_safe_rollback_keeps_a_healthy_connection():
    with SessionLocal() as db:
        assert db.execute(text("SELECT 1")).scalar_one() == 1
        safe_rollback(db)
        assert db.execute(text("SELECT 1")).scalar_one() == 1


class _RecordingLogger:
    """Deterministic stand-in for the module logger (caplog depends on global
    logging state that other tests can reconfigure)."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, BaseException | None]] = []

    def exception(self, msg, *args, **kwargs) -> None:
        import sys

        exc = sys.exc_info()[1]
        self.calls.append((msg % args if args else msg, exc))

    def __getattr__(self, name):  # info/warning/etc. are irrelevant here
        return lambda *a, **k: None


async def test_provider_error_is_preserved_when_rollback_breaks(
    client, monkeypatch
):
    with SessionLocal() as db:
        owner = User(
            name="reliability",
            email="reliability@test.io",
            role="teacher",
            password_hash="x",
        )
        db.add(owner)
        db.commit()
        project = StudioProject(
            owner_id=owner.id,
            chat_session_id="reliability-session",
            title="Reliability",
            status="draft",
        )
        db.add(project)
        db.commit()
        owner_id, project_id = owner.id, project.id

        brief = GenerationBrief(
            title="Quiz",
            original_request="Make a quiz",
            proficiency_level="Intermediate",
            module_type="quiz",
            status="ready",
        )
        monkeypatch.setattr(planner, "analyze_requirements", lambda **_: brief)

        def provider_down(**kwargs):
            raise AgentError(
                "LLM provider error: Error code: 503 - router policy class "
                '"default" queue max_wait_ms limit reached'
            )

        monkeypatch.setattr(orchestrator, "build_module", provider_down)
        invalidated: list[int] = []
        monkeypatch.setattr(db, "rollback", lambda: (_ for _ in ()).throw(_desync_error()))
        monkeypatch.setattr(db, "invalidate", lambda: invalidated.append(1))
        spy = _RecordingLogger()
        monkeypatch.setattr(studio_generation_service, "logger", spy)

        result = await _run_process(db, project, owner_id)

        assert invalidated == [1]
        assert result.kind == "error"
        assert result.error_code == "provider_capacity"
        assert "capacity" in result.text.lower()

        # The original provider failure is what was logged, not the rollback one.
        assert spy.calls and spy.calls[0][0] == "Studio generation failed"
        exc_text = str(spy.calls[0][1])
        assert "503" in exc_text or "queue max_wait" in exc_text
        assert "received 2 results" not in exc_text

        # The session is usable again after invalidation.
        assert db.execute(text("SELECT 1")).scalar_one() == 1


async def _run_process(db, project, owner_id):
    owner = db.get(User, owner_id)
    return studio_generation_service.process_message(db, project, owner, "Make a quiz")


@pytest.mark.skipif(settings.is_sqlite, reason="PostgreSQL connection recovery")
def test_postgres_connection_recovers_after_backend_termination():
    from app.db.session import engine

    with SessionLocal() as db:
        backend_pid = db.execute(text("SELECT pg_backend_pid()")).scalar_one()
        with engine.connect() as killer:
            killer.execute(text("SELECT pg_terminate_backend(:pid)"), {"pid": backend_pid})
            killer.commit()
        with pytest.raises(Exception):
            db.execute(text("SELECT 1"))
        safe_rollback(db)  # invalidates instead of raising
        assert db.execute(text("SELECT 1")).scalar_one() == 1
