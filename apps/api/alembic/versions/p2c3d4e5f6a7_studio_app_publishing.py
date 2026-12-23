"""Studio app publishing: published version pointer + share token (T2-A).

Revision ID: p2c3d4e5f6a7
Revises: o1b2c3d4e5f6
Create Date: 2026-12-23

Additive only: two nullable columns on studio_projects. Null = unpublished
(fail-closed public access). Downgrade drops only the new objects.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = 'p2c3d4e5f6a7'
down_revision: str | Sequence[str] | None = 'o1b2c3d4e5f6'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('studio_projects', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column('published_app_version_id', sa.Integer(), nullable=True)
        )
        batch_op.add_column(
            sa.Column('app_share_token', sa.String(length=64), nullable=True)
        )
        batch_op.create_foreign_key(
            'fk_studio_projects_published_app_version_id',
            'studio_app_versions',
            ['published_app_version_id'],
            ['id'],
        )
        batch_op.create_unique_constraint(
            'uq_studio_projects_app_share_token', ['app_share_token']
        )


def downgrade() -> None:
    with op.batch_alter_table('studio_projects', schema=None) as batch_op:
        batch_op.drop_constraint('uq_studio_projects_app_share_token', type_='unique')
        batch_op.drop_constraint(
            'fk_studio_projects_published_app_version_id', type_='foreignkey'
        )
        batch_op.drop_column('app_share_token')
        batch_op.drop_column('published_app_version_id')
