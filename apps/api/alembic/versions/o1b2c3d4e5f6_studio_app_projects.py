"""Studio app projects: kind column + app version/blob tables (Phase 9C-1).

Revision ID: o1b2c3d4e5f6
Revises: n0a1b2c3d4e5
Create Date: 2026-12-20

Additive only: existing artifact projects keep kind='artifact' via the server
default; no existing table is altered beyond two nullable/defaulted columns.
Downgrade drops only the new objects.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = 'o1b2c3d4e5f6'
down_revision: str | Sequence[str] | None = 'n0a1b2c3d4e5'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # New tables first: studio_projects.current_app_version_id references them.
    op.create_table(
        'studio_app_file_blobs',
        sa.Column('content_hash', sa.String(length=64), nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('size_bytes', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id']),
        sa.PrimaryKeyConstraint('content_hash'),
    )
    op.create_index(
        'ix_studio_app_file_blobs_owner_id',
        'studio_app_file_blobs',
        ['owner_id'],
        unique=False,
    )

    op.create_table(
        'studio_app_versions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('project_id', sa.Integer(), nullable=False),
        sa.Column('version_number', sa.Integer(), nullable=False),
        sa.Column('manifest_json', sa.Text(), nullable=False),
        sa.Column('template_version', sa.String(length=32), nullable=False),
        sa.Column('artifact_key', sa.String(length=128), nullable=True),
        sa.Column('build_status', sa.String(length=16), nullable=False),
        sa.Column('build_log', sa.Text(), nullable=True),
        sa.Column('description', sa.String(length=500), nullable=True),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['created_by'], ['users.id']),
        sa.ForeignKeyConstraint(['project_id'], ['studio_projects.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('project_id', 'version_number', name='uq_studio_app_versions_number'),
    )
    op.create_index(
        'ix_studio_app_versions_project_id',
        'studio_app_versions',
        ['project_id'],
        unique=False,
    )

    with op.batch_alter_table('studio_projects', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column('kind', sa.String(length=16), nullable=False, server_default='artifact')
        )
        batch_op.add_column(
            sa.Column('current_app_version_id', sa.Integer(), nullable=True)
        )
        batch_op.create_foreign_key(
            'fk_studio_projects_current_app_version_id',
            'studio_app_versions',
            ['current_app_version_id'],
            ['id'],
        )


def downgrade() -> None:
    with op.batch_alter_table('studio_projects', schema=None) as batch_op:
        batch_op.drop_constraint('fk_studio_projects_current_app_version_id', type_='foreignkey')
        batch_op.drop_column('current_app_version_id')
        batch_op.drop_column('kind')

    op.drop_index('ix_studio_app_versions_project_id', table_name='studio_app_versions')
    op.drop_table('studio_app_versions')
    op.drop_index('ix_studio_app_file_blobs_owner_id', table_name='studio_app_file_blobs')
    op.drop_table('studio_app_file_blobs')
