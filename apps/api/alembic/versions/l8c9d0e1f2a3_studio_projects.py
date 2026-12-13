"""persistent AI Studio projects.

Revision ID: l8c9d0e1f2a3
Revises: k7b8c9d0e1f2
Create Date: 2026-12-13 15:00:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = 'l8c9d0e1f2a3'
down_revision: str | Sequence[str] | None = 'k7b8c9d0e1f2'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'studio_projects',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=False),
        sa.Column('content_module_id', sa.Integer(), nullable=True),
        sa.Column('chat_session_id', sa.String(length=100), nullable=False),
        sa.Column('title', sa.String(length=255), nullable=False),
        sa.Column('status', sa.String(length=30), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['content_module_id'], ['content_modules.id'], ),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('chat_session_id', name='uq_studio_projects_chat_session_id'),
        sa.UniqueConstraint('content_module_id', name='uq_studio_projects_content_module_id'),
    )
    with op.batch_alter_table('studio_projects', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_studio_projects_id'), ['id'], unique=False)
        batch_op.create_index(batch_op.f('ix_studio_projects_owner_id'), ['owner_id'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('studio_projects', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_studio_projects_owner_id'))
        batch_op.drop_index(batch_op.f('ix_studio_projects_id'))
    op.drop_table('studio_projects')
