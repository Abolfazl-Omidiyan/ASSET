"""Phase T3-A: source-file browsing and validated direct edits.

Owner-only reads of persisted version files; src/-only editable surface;
saves create a NEW immutable version through the existing build pipeline;
failed builds preserve the last successful version; published versions and
their grading manifests are never mutated by edits.
"""

from __future__ import annotations

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.db.session import SessionLocal
from app.models.studio_app import StudioAppVersion
from app.services.builder import service as builder_service
from tests.test_studio_builder_github import _make_project
from tests.test_studio_builder_publishing import _build

pytestmark = pytest.mark.anyio


def _setup(db):
    owner, project = _make_project(db)
    vid = _build(db, owner=owner, project=project)
    return owner, project, vid


def test_owner_lists_and_reads_persisted_source_files():
    with SessionLocal() as db:
        _owner, project, vid = _setup(db)
        listing = builder_service.list_app_source_files(db, project, vid)
        paths = {f["path"] for f in listing["files"]}
        assert "src/App.tsx" in paths
        assert "package.json" not in paths  # protected: not listed as source
        app_file = builder_service.get_app_source_file(db, project, vid, "src/App.tsx")
        assert "itinerary" in app_file["content"]  # injected bundle data
        assert app_file["editable"] is True


def test_cross_owner_and_protected_paths_rejected():
    with SessionLocal() as db:
        _owner, project, vid = _setup(db)
        _other, other_project = _make_project(db)

        with pytest.raises(HTTPException) as ei:
            builder_service.list_app_source_files(db, other_project, vid)
        assert ei.value.status_code == 404

        for protected in ("package.json", "package-lock.json", "vite.config.ts",
                          "tsconfig.app.json", ".env", "src/evil.exe"):
            with pytest.raises(HTTPException) as ei:
                builder_service.get_app_source_file(db, project, vid, protected)
            assert ei.value.status_code in (403, 404)

        for traversal in ("../secret", "src/../../etc/passwd", "/etc/passwd"):
            with pytest.raises(HTTPException) as ei:
                builder_service.get_app_source_file(db, project, vid, traversal)
            assert ei.value.status_code == 404


def test_protected_and_invalid_edits_rejected_without_version():
    with SessionLocal() as db:
        owner, project, vid = _setup(db)
        before = db.scalar(select(func.count(StudioAppVersion.id)).where(
            StudioAppVersion.project_id == project.id))

        for edits, status in [
            ({"package.json": "{}"}, 403),
            ({"vite.config.ts": "x"}, 403),
            ({"src/App.tsx": "binary\x00content"}, 422),
            ({"src/App.tsx": "x" * 300000}, 422),
            ({"../src/App.tsx": "x"}, 404),
        ]:
            with pytest.raises(HTTPException) as ei:
                builder_service.save_source_edit(
                    db, project, owner, vid, edits, f"edit-key-{status}-{len(edits)}"
                )
            assert ei.value.status_code == status

        after = db.scalar(select(func.count(StudioAppVersion.id)).where(
            StudioAppVersion.project_id == project.id))
        assert after == before


def test_valid_edit_creates_new_version_preserving_history_and_published():
    with SessionLocal() as db:
        owner, project, vid = _setup(db)
        v1_content = builder_service.get_app_source_file(
            db, project, vid, "src/App.tsx")["content"]
        v1_manifest_hash = db.get(StudioAppVersion, vid).grading_manifest_hash
        summary = builder_service.publish_app_version(db, project, vid)
        share = summary["share_token"]
        public_before, _ = builder_service.read_published_preview_file(db, share, "")

        result = builder_service.save_source_edit(
            db, project, owner, vid,
            {"src/App.tsx": v1_content.replace("Travel Vocabulary", "Travel Vocabulary X")},
            "edit-key-valid-0001",
        )
        assert result["ok"] is True
        db.expire_all()
        assert result["version_id"] != vid
        v2 = db.get(StudioAppVersion, result["version_id"])
        assert v2.version_number == 2
        assert db.get(type(project), project.id).current_app_version_id == v2.id

        # History immutable: v1 content and manifest hash unchanged.
        v1_after = builder_service.get_app_file(
            db, db.get(type(project), project.id), vid, "src/App.tsx")["content"]
        assert v1_after == v1_content
        assert db.get(StudioAppVersion, vid).grading_manifest_hash == v1_manifest_hash
        # Published pointer unchanged; public still serves v1 artifact.
        db.refresh(project)
        assert project.published_app_version_id == vid
        public_after, _ = builder_service.read_published_preview_file(db, share, "")
        assert public_after == public_before

        # Idempotent replay: same key returns the same outcome, no new version.
        replay = builder_service.save_source_edit(
            db, project, owner, vid,
            {"src/App.tsx": v1_content.replace("Travel Vocabulary", "Travel Vocabulary X")},
            "edit-key-valid-0001",
        )
        assert replay["deduplicated"] is True
        assert replay["version_id"] == result["version_id"]


def test_failed_build_edit_preserves_last_good_version():
    with SessionLocal() as db:
        owner, project, vid = _setup(db)
        result = builder_service.save_source_edit(
            db, project, owner, vid,
            {"src/App.tsx": "// BUILD_FAIL marker"},
            "edit-key-fail-0001",
        )
        assert result["ok"] is False  # mock executor simulates compile failure
        db.refresh(project)
        assert project.current_app_version_id == vid  # last good still current
        count = db.scalar(select(func.count(StudioAppVersion.id)).where(
            StudioAppVersion.project_id == project.id))
        assert count == 1


def test_stale_base_version_rejected():
    with SessionLocal() as db:
        owner, project, vid = _setup(db)
        v2 = builder_service.save_source_edit(
            db, project, owner, vid,
            {"src/App.tsx": builder_service.get_app_source_file(
                db, project, vid, "src/App.tsx")["content"] + "\n// tweak\n"},
            "edit-key-stale-0001",
        )
        assert v2["ok"] is True
        # Editing the now-stale v1 again must fail closed.
        with pytest.raises(HTTPException) as ei:
            builder_service.save_source_edit(
                db, project, owner, vid,
                {"src/App.tsx": "// stale edit"},
                "edit-key-stale-0002",
            )
        assert ei.value.status_code == 409
