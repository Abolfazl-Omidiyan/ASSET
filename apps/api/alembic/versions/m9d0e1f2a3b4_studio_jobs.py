"""durable AI Studio jobs and replayable events.

Revision ID: m9d0e1f2a3b4
Revises: l8c9d0e1f2a3
Create Date: 2026-12-13 17:00:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = 'm9d0e1f2a3b4'
down_revision: str | Sequence[str] | None = 'l8c9d0e1f2a3'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'studio_jobs',
        sa.Column('id', sa.String(length=40), nullable=False),
        sa.Column('project_id', sa.Integer(), nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=False),
        sa.Column('user_message_id', sa.Integer(), nullable=False),
        sa.Column('job_type', sa.String(length=30), nullable=False),
        sa.Column('status', sa.String(length=30), nullable=False),
        sa.Column('idempotency_key', sa.String(length=100), nullable=False),
        sa.Column('active_key', sa.Integer(), nullable=True),
        sa.Column('base_module_id', sa.Integer(), nullable=True),
        sa.Column('base_version_id', sa.Integer(), nullable=True),
        sa.Column('result_module_id', sa.Integer(), nullable=True),
        sa.Column('result_version_id', sa.Integer(), nullable=True),
        sa.Column('error_code', sa.String(length=50), nullable=True),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('attempt_count', sa.Integer(), nullable=False),
        sa.Column('lease_owner', sa.String(length=100), nullable=True),
        sa.Column('lease_expires_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.Column('started_at', sa.DateTime(), nullable=True),
        sa.Column('completed_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['project_id'], ['studio_projects.id'], ),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ),
        sa.ForeignKeyConstraint(['user_message_id'], ['chat_history.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('project_id', 'idempotency_key', name='uq_studio_jobs_project_idempotency'),
        sa.UniqueConstraint('active_key', name='uq_studio_jobs_active_key'),
    )
    with op.batch_alter_table('studio_jobs', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_studio_jobs_project_id'), ['project_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_studio_jobs_owner_id'), ['owner_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_studio_jobs_status'), ['status'], unique=False)
        batch_op.create_index(batch_op.f('ix_studio_jobs_lease_expires_at'), ['lease_expires_at'], unique=False)

    op.create_table(
        'studio_job_events',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('job_id', sa.String(length=40), nullable=False),
        sa.Column('seq', sa.Integer(), nullable=False),
        sa.Column('event_type', sa.String(length=40), nullable=False),
        sa.Column('payload_json', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['job_id'], ['studio_jobs.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('job_id', 'seq', name='uq_studio_job_events_job_seq'),
    )
    with op.batch_alter_table('studio_job_events', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_studio_job_events_job_id'), ['job_id'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('studio_job_events', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_studio_job_events_job_id'))
    op.drop_table('studio_job_events')
    with op.batch_alter_table('studio_jobs', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_studio_jobs_lease_expires_at'))
        batch_op.drop_index(batch_op.f('ix_studio_jobs_status'))
        batch_op.drop_index(batch_op.f('ix_studio_jobs_owner_id'))
        batch_op.drop_index(batch_op.f('ix_studio_jobs_project_id'))
    op.drop_table('studio_jobs')
