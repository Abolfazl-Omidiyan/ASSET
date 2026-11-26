"""content_modules.artifact_json for typed artifacts.

Revision ID: g3c4d5e6f7a8
Revises: f2b3c4d5e6f7
Create Date: 2026-11-27 10:00:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = 'g3c4d5e6f7a8'
down_revision: Union[str, Sequence[str], None] = 'f2b3c4d5e6f7'
branch_labels = None
depends_on = None

def upgrade() -> None:
    with op.batch_alter_table('content_modules', schema=None) as batch_op:
        batch_op.add_column(sa.Column('artifact_json', sa.Text(), nullable=True))

def downgrade() -> None:
    with op.batch_alter_table('content_modules', schema=None) as batch_op:
        batch_op.drop_column('artifact_json')