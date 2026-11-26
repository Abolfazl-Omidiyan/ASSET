"""chat_attachments table for durable image persistence.

Revision ID: e1a2b3c4d5e6
Revises: d9a4c1e7b6f2
Create Date: 2026-11-26 12:00:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = 'e1a2b3c4d5e6'
down_revision: Union[str, Sequence[str], None] = 'd9a4c1e7b6f2'
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.create_table(
        'chat_attachments',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('message_id', sa.Integer(), sa.ForeignKey('chat_history.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('learner_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False, index=True),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('mime', sa.String(100), nullable=False),
        sa.Column('data', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )

def downgrade() -> None:
    op.drop_table('chat_attachments')