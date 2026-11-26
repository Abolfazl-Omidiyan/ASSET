"""content_jobs table for durable Agent Studio generation jobs.

Revision ID: f2b3c4d5e6f7
Revises: e1a2b3c4d5e6
Create Date: 2026-11-26 13:00:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = 'f2b3c4d5e6f7'
down_revision: Union[str, Sequence[str], None] = 'e1a2b3c4d5e6'
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.create_table(
        'content_jobs',
        sa.Column('id', sa.String(40), primary_key=True),
        sa.Column('teacher_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False, index=True),
        sa.Column('prompt', sa.Text(), nullable=False),
        sa.Column('level', sa.String(20), nullable=False),
        sa.Column('module_type', sa.String(40), nullable=False),
        sa.Column('length', sa.String(20), nullable=True),
        sa.Column('subject', sa.String(80), nullable=True),
        sa.Column('status', sa.String(20), nullable=False, index=True),
        sa.Column('progress', sa.Integer(), nullable=False),
        sa.Column('stage', sa.String(40), nullable=False),
        sa.Column('module_id', sa.Integer(), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )

def downgrade() -> None:
    op.drop_table('content_jobs')