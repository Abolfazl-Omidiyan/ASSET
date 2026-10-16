"""phase 8: agent memory store + spaced-repetition schedule

Revision ID: d4f8a1c6b920
Revises: c1a9f3d2e6b7
Create Date: 2026-10-16 22:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd4f8a1c6b920'
down_revision: Union[str, Sequence[str], None] = 'c1a9f3d2e6b7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # --- spaced repetition on the mastery table ---
    with op.batch_alter_table('skill_mastery', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column('interval_days', sa.Integer(), nullable=False, server_default='0')
        )
        batch_op.add_column(
            sa.Column('ease', sa.Float(), nullable=False, server_default='2.5')
        )
        batch_op.add_column(sa.Column('last_practiced_at', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('due_at', sa.DateTime(), nullable=True))
        batch_op.create_index(batch_op.f('ix_skill_mastery_due_at'), ['due_at'], unique=False)

    # --- append-only agent memory store ---
    op.create_table(
        'agent_memories',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('learner_id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=30), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('skill', sa.String(length=100), nullable=True),
        sa.Column('importance', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('source_ref', sa.String(length=100), nullable=True),
        sa.Column('tags', sa.String(length=255), nullable=True),
        sa.Column('uses', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('last_used_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['learner_id'], ['users.id'], ),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('agent_memories', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_agent_memories_id'), ['id'], unique=False)
        batch_op.create_index(
            batch_op.f('ix_agent_memories_learner_id'), ['learner_id'], unique=False
        )
        batch_op.create_index(batch_op.f('ix_agent_memories_kind'), ['kind'], unique=False)
        batch_op.create_index(batch_op.f('ix_agent_memories_skill'), ['skill'], unique=False)
        batch_op.create_index(
            batch_op.f('ix_agent_memories_created_at'), ['created_at'], unique=False
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('agent_memories', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_agent_memories_created_at'))
        batch_op.drop_index(batch_op.f('ix_agent_memories_skill'))
        batch_op.drop_index(batch_op.f('ix_agent_memories_kind'))
        batch_op.drop_index(batch_op.f('ix_agent_memories_learner_id'))
        batch_op.drop_index(batch_op.f('ix_agent_memories_id'))
    op.drop_table('agent_memories')

    with op.batch_alter_table('skill_mastery', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_skill_mastery_due_at'))
        batch_op.drop_column('due_at')
        batch_op.drop_column('last_practiced_at')
        batch_op.drop_column('ease')
        batch_op.drop_column('interval_days')
