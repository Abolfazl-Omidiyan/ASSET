"""phase 4: practice questions, agent runs, question skill, module verification

Revision ID: 9a2c1f4b7d3e
Revises: 7f60101b718d
Create Date: 2026-10-16 18:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9a2c1f4b7d3e'
down_revision: Union[str, Sequence[str], None] = '7f60101b718d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # --- new column: per-question mastery skill on module questions ---
    with op.batch_alter_table('module_questions', schema=None) as batch_op:
        batch_op.add_column(sa.Column('skill', sa.String(length=100), nullable=True))

    # --- new column: verifier output on generated modules ---
    with op.batch_alter_table('content_modules', schema=None) as batch_op:
        batch_op.add_column(sa.Column('verification', sa.Text(), nullable=True))

    # --- chat practice questions (server-side answer keys) ---
    op.create_table(
        'practice_questions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('learner_id', sa.Integer(), nullable=False),
        sa.Column('session_id', sa.String(length=100), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('skill', sa.String(length=100), nullable=True),
        sa.Column('question', sa.Text(), nullable=False),
        sa.Column('options', sa.Text(), nullable=True),
        sa.Column('answer', sa.Text(), nullable=False),
        sa.Column('explanation', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['learner_id'], ['users.id'], ),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('practice_questions', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_practice_questions_id'), ['id'], unique=False)
        batch_op.create_index(batch_op.f('ix_practice_questions_learner_id'), ['learner_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_practice_questions_session_id'), ['session_id'], unique=False)

    # --- agent-step observability + cost ledger ---
    op.create_table(
        'agent_runs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=True),
        sa.Column('flow', sa.String(length=50), nullable=False),
        sa.Column('step', sa.String(length=50), nullable=False),
        sa.Column('agent', sa.String(length=50), nullable=False),
        sa.Column('status', sa.String(length=30), nullable=False),
        sa.Column('latency_ms', sa.Integer(), nullable=False),
        sa.Column('prompt_tokens', sa.Integer(), nullable=False),
        sa.Column('completion_tokens', sa.Integer(), nullable=False),
        sa.Column('module_id', sa.Integer(), nullable=True),
        sa.Column('billable', sa.Integer(), nullable=False),
        sa.Column('detail', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('agent_runs', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_agent_runs_id'), ['id'], unique=False)
        batch_op.create_index(batch_op.f('ix_agent_runs_user_id'), ['user_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_agent_runs_created_at'), ['created_at'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('agent_runs', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_agent_runs_created_at'))
        batch_op.drop_index(batch_op.f('ix_agent_runs_user_id'))
        batch_op.drop_index(batch_op.f('ix_agent_runs_id'))
    op.drop_table('agent_runs')

    with op.batch_alter_table('practice_questions', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_practice_questions_session_id'))
        batch_op.drop_index(batch_op.f('ix_practice_questions_learner_id'))
        batch_op.drop_index(batch_op.f('ix_practice_questions_id'))
    op.drop_table('practice_questions')

    with op.batch_alter_table('content_modules', schema=None) as batch_op:
        batch_op.drop_column('verification')

    with op.batch_alter_table('module_questions', schema=None) as batch_op:
        batch_op.drop_column('skill')
