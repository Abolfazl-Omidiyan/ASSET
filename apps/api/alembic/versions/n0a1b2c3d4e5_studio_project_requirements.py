"""accumulated requirement state for AI Studio projects.

Revision ID: n0a1b2c3d4e5
Revises: m9d0e1f2a3b4
Create Date: 2026-12-17 17:00:00.000000

Additive only: a nullable JSON column; existing rows stay valid.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = 'n0a1b2c3d4e5'
down_revision: str | Sequence[str] | None = 'm9d0e1f2a3b4'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('studio_projects', schema=None) as batch_op:
        batch_op.add_column(sa.Column('requirements_json', sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('studio_projects', schema=None) as batch_op:
        batch_op.drop_column('requirements_json')
