"""PostgreSQL DDL compilation for metadata create/drop.

This reproduces the CI teardown failure without requiring a live PostgreSQL
server: unnamed ``use_alter`` foreign keys cannot be emitted as
``ALTER TABLE ... DROP CONSTRAINT``.
"""

from __future__ import annotations

from sqlalchemy import create_mock_engine

from app.db.base import Base


def _postgres_ddl() -> str:
    statements: list[str] = []
    engine = None

    def executor(sql, *args, **kwargs):
        statements.append(str(sql.compile(dialect=engine.dialect)))

    engine = create_mock_engine("postgresql+psycopg://", executor)
    Base.metadata.create_all(bind=engine, checkfirst=False)
    Base.metadata.drop_all(bind=engine, checkfirst=False)
    return "\n".join(statements)


def test_postgres_metadata_create_and_drop_compile():
    ddl = _postgres_ddl()
    assert "fk_content_modules_current_version_id" in ddl
    assert "fk_content_modules_published_version_id" in ddl
    assert "DROP TABLE content_modules" in ddl
