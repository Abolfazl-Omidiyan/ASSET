"""Phase 9C-6: reference B1 travel vocabulary matching game.

Template/stub generation must produce a real interactive game (not a
placeholder), and stub revisions must preserve it while applying targeted
edits. Integration uses the mock executor (no code execution, no network).
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.studio_app import StudioAppVersion
from app.services.builder import service as builder_service

pytestmark = pytest.mark.anyio

PROMPT = "Create a B1 travel vocabulary matching game with itinerary and boarding pass."

VOCAB = ["itinerary", "boarding pass", "luggage", "destination",
         "accommodation", "departure", "passport"]


def test_template_generates_functioning_matching_game():
    # T2-B3: the template carries bundle-data TOKENS, not answers — per-job
    # injection fills them with uncorrelated random ids (see execute path).
    app_tsx = builder_service.template_files(PROMPT)["src/App.tsx"]
    assert "__GAME_WORDS_JSON__" in app_tsx
    assert "__GAME_DEFS_JSON__" in app_tsx
    assert "correct_matches" not in app_tsx
    assert "evaluation" not in app_tsx
    # Interactive behaviour markers: pairing, server submission, replay.
    for marker in ("pickWord", "pickDef", "asset-app-submit",
                   "Server-verified score", "Play again", "Submit answers"):
        assert marker in app_tsx, marker
    # Request traceability preserved (existing foundation-test contract).
    assert PROMPT in app_tsx


def test_stub_revision_preserves_game_and_retitles():
    created = builder_service.template_files(PROMPT)
    revised = builder_service._stub_file_set(created, 'Change the title to "Airport Adventure"')
    app_tsx = revised["src/App.tsx"]
    assert builder_service._GAME_MARKER in app_tsx
    assert '"Airport Adventure"' in app_tsx
    assert "pickDef" in app_tsx  # game preserved (tokens still to inject on execute)


def test_stub_revision_without_title_keeps_game():
    created = builder_service.template_files(PROMPT)
    revised = builder_service._stub_file_set(created, "Add a dark mode toggle")
    assert "__GAME_WORDS_JSON__" in revised["src/App.tsx"]
    assert "dark mode" in revised["src/App.tsx"]  # edit request recorded


def test_reference_game_create_and_revise_persist_versions():
    from tests.test_studio_builder_github import (
        _make_job,
        _make_project,
        finalize_test_job,
    )

    with SessionLocal() as db:
        owner, project = _make_project(db)
        job1 = _make_job(db, project, owner, PROMPT)
        out1 = builder_service.execute_app_job(db, job1, project, owner, PROMPT)
        assert out1.kind == "artifact", out1.error_code
        finalize_test_job(db, job1)

        job2 = _make_job(db, project, owner, 'Change the title to "Airport Adventure"')
        out2 = builder_service.execute_app_job(
            db, job2, project, owner, 'Change the title to "Airport Adventure"'
        )
        assert out2.kind == "artifact", out2.error_code
        finalize_test_job(db, job2)
        assert out2.version_id != out1.version_id

        db.expire_all()
        versions = list(
            db.scalars(
                select(StudioAppVersion)
                .where(StudioAppVersion.project_id == project.id)
                .order_by(StudioAppVersion.version_number)
            )
        )
        assert [v.version_number for v in versions] == [1, 2]  # v1 preserved
        v1 = builder_service.get_app_file(db, project, versions[0].id, "src/App.tsx")["content"]
        v2 = builder_service.get_app_file(db, project, versions[1].id, "src/App.tsx")["content"]
        assert "boarding pass" in v1 and "Play again" in v1
        assert '"Airport Adventure"' in v2 and "itinerary" in v2
        assert project.current_app_version_id == versions[1].id
        # T2-B3: both versions carry a registered grading manifest.
        assert versions[0].grading_manifest_hash
        assert versions[1].grading_manifest_hash
