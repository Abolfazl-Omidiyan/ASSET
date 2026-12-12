"""Phase 1D legacy snapshot backfill (migration helper)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

from sqlalchemy import create_engine, text


def _migration_module():
    path = (
        Path(__file__).resolve().parents[1]
        / "alembic"
        / "versions"
        / "k7b8c9d0e1f2_publication_snapshots.py"
    )
    spec = importlib.util.spec_from_file_location("phase1d_publication_migration", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _legacy_database(path: Path):
    engine = create_engine(f"sqlite:///{path.as_posix()}")
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE content_modules (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                module_type TEXT NOT NULL,
                level TEXT NOT NULL,
                topic TEXT,
                body TEXT,
                summary TEXT,
                confidence REAL NOT NULL DEFAULT 0,
                created_by INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                published_version_id INTEGER,
                status TEXT NOT NULL
            )
        """))
        conn.execute(text("""
            CREATE TABLE content_module_versions (
                id INTEGER PRIMARY KEY,
                module_id INTEGER NOT NULL,
                snapshot_json TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE module_questions (
                id INTEGER PRIMARY KEY,
                module_id INTEGER NOT NULL,
                position INTEGER NOT NULL,
                question TEXT NOT NULL,
                options TEXT,
                answer TEXT NOT NULL,
                explanation TEXT,
                skill TEXT
            )
        """))

        def module(module_id, *, published, status="published"):
            conn.execute(
                text("""
                    INSERT INTO content_modules
                    (id, title, module_type, level, topic, body, summary,
                     confidence, created_by, created_at, published_version_id, status)
                    VALUES (:id, :title, 'quiz', 'Intermediate', 'Topic', 'Body',
                            'Summary', 0.8, 7, '2026-12-09T12:00:00', :published, :status)
                """),
                {
                    "id": module_id,
                    "title": f"Module {module_id}",
                    "published": published,
                    "status": status,
                },
            )

        def version(version_id, module_id):
            conn.execute(
                text(
                    "INSERT INTO content_module_versions (id, module_id) "
                    "VALUES (:id, :module_id)"
                ),
                {"id": version_id, "module_id": module_id},
            )

        module(1, published=10)
        version(10, 1)
        conn.execute(text("""
            INSERT INTO module_questions
            (id, module_id, position, question, options, answer, explanation, skill)
            VALUES (100, 1, 0, 'Question?', '["a","b"]', 'a', 'Because', 'Skill')
        """))

        module(2, published=None)
        module(3, published=30)  # version missing
        module(4, published=40)  # foreign version
        version(40, 5)
        module(5, published=None, status="draft")
        module(6, published=60)
        version(60, 6)
        conn.execute(text("""
            INSERT INTO module_questions
            (id, module_id, position, question, options, answer, explanation, skill)
            VALUES (600, 6, 0, 'Question?', 'not-json', 'a', NULL, NULL)
        """))

    return engine


def test_legacy_backfill_fills_only_valid_versions(tmp_path):
    migration = _migration_module()
    engine = _legacy_database(tmp_path / "legacy.db")

    with engine.begin() as conn:
        filled, skipped = migration._backfill_publication_snapshots(conn)

    assert filled == 1
    assert len(skipped) == 4
    joined = "\n".join(skipped)
    assert "module 2" in joined
    assert "module 3" in joined
    assert "module 4" in joined
    assert "module 6" in joined

    with engine.connect() as conn:
        snapshot_json = conn.execute(
            text("SELECT snapshot_json FROM content_module_versions WHERE id = 10")
        ).scalar_one()
        snapshot = json.loads(snapshot_json)
        assert snapshot["schema_version"] == 1
        assert snapshot["module_id"] == 1
        assert snapshot["title"] == "Module 1"
        assert snapshot["body"] == "Body"
        assert snapshot["questions"] == [
            {
                "id": 100,
                "position": 0,
                "question": "Question?",
                "options": ["a", "b"],
                "answer": "a",
                "explanation": "Because",
                "skill": "Skill",
            }
        ]

        assert conn.execute(
            text("SELECT snapshot_json FROM content_module_versions WHERE id = 60")
        ).scalar_one() is None
        assert conn.execute(
            text("SELECT snapshot_json FROM content_module_versions WHERE id = 40")
        ).scalar_one() is None
