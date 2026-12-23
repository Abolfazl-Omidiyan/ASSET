"""Studio app learner attempts for published apps (Phase T2-B1).

Revision ID: q3d4e5f6a7b8
Revises: p2c3d4e5f6a7
Create Date: 2026-12-23

Additive only: one new table. Attempt scores are client-reported and stored
as unverified (never fed into server-graded mastery).
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = 'q3d4e5f6a7b8'
down_revision: str | Sequence[str] | None = 'p2c3d4e5f6a7'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'studio_app_attempts',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('learner_id', sa.Integer(), nullable=False),
        sa.Column('project_id', sa.Integer(), nullable=False),
        sa.Column('app_version_id', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=32), nullable=False),
        sa.Column('verification', sa.String(length=40), nullable=False),
        sa.Column('client_score', sa.Integer(), nullable=False),
        sa.Column('client_max_score', sa.Integer(), nullable=True),
        sa.Column('completed', sa.Boolean(), nullable=False),
        sa.Column('payload_json', sa.Text(), nullable=True),
        sa.Column('idempotency_key', sa.String(length=128), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['app_version_id'], ['studio_app_versions.id']),
        sa.ForeignKeyConstraint(['learner_id'], ['users.id']),
        sa.ForeignKeyConstraint(
            ['project_id'], ['studio_projects.id'], ondelete='CASCADE'
        ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint(
            'learner_id', 'idempotency_key',
            name='uq_studio_app_attempts_idempotency',
        ),
    )
    op.create_index(
        'ix_studio_app_attempts_learner_id',
        'studio_app_attempts', ['learner_id'], unique=False,
    )
    op.create_index(
        'ix_studio_app_attempts_project_id',
        'studio_app_attempts', ['project_id'], unique=False,
    )
    op.create_index(
        'ix_studio_app_attempts_app_version_id',
        'studio_app_attempts', ['app_version_id'], unique=False,
    )


def downgrade() -> None:
    op.drop_index('ix_studio_app_attempts_app_version_id', table_name='studio_app_attempts')
    op.drop_index('ix_studio_app_attempts_project_id', table_name='studio_app_attempts')
    op.drop_index('ix_studio_app_attempts_learner_id', table_name='studio_app_attempts')
    op.drop_table('studio_app_attempts')
