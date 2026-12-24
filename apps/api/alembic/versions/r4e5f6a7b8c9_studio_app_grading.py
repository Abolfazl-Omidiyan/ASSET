"""Studio app server-side grading: manifest storage + graded totals (T2-B2).

Revision ID: r4e5f6a7b8c9
Revises: q3d4e5f6a7b8
Create Date: 2026-12-23

Additive only: nullable columns. Existing rows keep NULL manifest (not
gradable) and NULL server totals (unverified T2-B1 semantics unchanged).
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = 'r4e5f6a7b8c9'
down_revision: str | Sequence[str] | None = 'q3d4e5f6a7b8'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('studio_app_versions', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column('grading_manifest_json', sa.Text(), nullable=True)
        )
        batch_op.add_column(
            sa.Column('grading_manifest_hash', sa.String(length=64), nullable=True)
        )
    with op.batch_alter_table('studio_app_attempts', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column('server_score', sa.Integer(), nullable=True)
        )
        batch_op.add_column(
            sa.Column('server_max_score', sa.Integer(), nullable=True)
        )
        batch_op.add_column(
            sa.Column('round_results_json', sa.Text(), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table('studio_app_attempts', schema=None) as batch_op:
        batch_op.drop_column('round_results_json')
        batch_op.drop_column('server_max_score')
        batch_op.drop_column('server_score')
    with op.batch_alter_table('studio_app_versions', schema=None) as batch_op:
        batch_op.drop_column('grading_manifest_hash')
        batch_op.drop_column('grading_manifest_json')
