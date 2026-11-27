"""assessment_attempts table.

Revision ID: j6f7a8b9c0d1
Revises: i5e6f7a8b9c0
Create Date: 2026-11-27 15:00:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = 'j6f7a8b9c0d1'
down_revision: Union[str, Sequence[str], None] = 'i5e6f7a8b9c0'
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.create_table(
        'assessment_attempts',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('learner_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False, index=True),
        sa.Column('module_id', sa.Integer(), sa.ForeignKey('content_modules.id'), nullable=False, index=True),
        sa.Column('published_version_id', sa.Integer(), sa.ForeignKey('content_module_versions.id'), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('submitted_at', sa.DateTime(), nullable=True),
        sa.Column('score', sa.Float(), nullable=True),
        sa.Column('answers_json', sa.Text(), nullable=True),
        sa.Column('result_json', sa.Text(), nullable=True),
    )

def downgrade() -> None:
    op.drop_table('assessment_attempts')