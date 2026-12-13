"""publication snapshots on content_module_versions.

Revision ID: k7b8c9d0e1f2
Revises: j6f7a8b9c0d1
Create Date: 2026-12-09 12:00:00.000000

Backfills the currently published version of each module from the best
available current representation. Historical module metadata and question rows
were never versioned, so this cannot reconstruct what a learner saw earlier.
"""
from __future__ import annotations

import json
from typing import Any, Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'k7b8c9d0e1f2'
down_revision: Union[str, Sequence[str], None] = 'j6f7a8b9c0d1'
branch_labels = None
depends_on = None

SNAPSHOT_SCHEMA_VERSION = 1


def _iso(value: Any) -> Any:
    return value.isoformat() if hasattr(value, "isoformat") else value


def _options(raw: Any) -> list[str]:
    if not raw:
        return []
    parsed = json.loads(raw)
    if not isinstance(parsed, list):
        raise ValueError("options is not a list")
    return [str(item) for item in parsed]


def _snapshot(module: Any, questions: list[Any]) -> dict[str, Any]:
    return {
        "schema_version": SNAPSHOT_SCHEMA_VERSION,
        "module_id": int(module["id"]),
        "title": module["title"],
        "module_type": module["module_type"],
        "level": module["level"],
        "topic": module["topic"],
        "body": module["body"],
        "summary": module["summary"],
        "confidence": float(module["confidence"] or 0.0),
        "created_by": int(module["created_by"]),
        "created_at": _iso(module["created_at"]),
        "questions": [
            {
                "id": int(question["id"]),
                "position": int(question["position"] or 0),
                "question": question["question"],
                "options": _options(question["options"]),
                "answer": question["answer"] or "",
                "explanation": question["explanation"],
                "skill": question["skill"],
            }
            for question in questions
        ],
    }


def _backfill_publication_snapshots(bind) -> tuple[int, list[str]]:
    """Backfill published versions; return (filled, skipped reports)."""
    modules = bind.execute(
        sa.text(
            "SELECT id, title, module_type, level, topic, body, summary, "
            "confidence, created_by, created_at, published_version_id, status "
            "FROM content_modules ORDER BY id"
        )
    ).mappings().all()

    filled = 0
    skipped: list[str] = []
    for module in modules:
        module_id = int(module["id"])
        published_version_id = module["published_version_id"]
        if published_version_id is None:
            if module["status"] == "published":
                skipped.append(
                    f"module {module_id}: published without published_version_id"
                )
            continue

        version = bind.execute(
            sa.text(
                "SELECT id, module_id FROM content_module_versions WHERE id = :version_id"
            ),
            {"version_id": published_version_id},
        ).mappings().first()
        if version is None:
            skipped.append(
                f"module {module_id}: published version {published_version_id} does not exist"
            )
            continue
        if int(version["module_id"]) != module_id:
            skipped.append(
                f"module {module_id}: published version {published_version_id} "
                f"belongs to module {version['module_id']}"
            )
            continue

        question_rows = bind.execute(
            sa.text(
                "SELECT id, position, question, options, answer, explanation, skill "
                "FROM module_questions WHERE module_id = :module_id "
                "ORDER BY position, id"
            ),
            {"module_id": module_id},
        ).mappings().all()
        try:
            snapshot = _snapshot(module, list(question_rows))
        except (TypeError, ValueError) as exc:
            skipped.append(f"module {module_id}: {exc}")
            continue

        updated = bind.execute(
            sa.text(
                "UPDATE content_module_versions SET snapshot_json = :snapshot "
                "WHERE id = :version_id AND module_id = :module_id"
            ),
            {
                "snapshot": json.dumps(
                    snapshot,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                ),
                "version_id": published_version_id,
                "module_id": module_id,
            },
        )
        if updated.rowcount != 1:
            skipped.append(
                f"module {module_id}: published version {published_version_id} "
                "was not updated"
            )
            continue
        filled += 1

    return filled, skipped


def upgrade() -> None:
    with op.batch_alter_table('content_module_versions', schema=None) as batch_op:
        batch_op.add_column(sa.Column('snapshot_json', sa.Text(), nullable=True))

    filled, skipped = _backfill_publication_snapshots(op.get_bind())
    print(f"Phase 1D snapshot backfill: filled={filled} skipped={len(skipped)}")
    for report in skipped:
        print(f"Phase 1D snapshot backfill skipped {report}")


def downgrade() -> None:
    with op.batch_alter_table('content_module_versions', schema=None) as batch_op:
        batch_op.drop_column('snapshot_json')
