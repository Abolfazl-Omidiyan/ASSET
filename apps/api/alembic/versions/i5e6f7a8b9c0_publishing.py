"""publishing: published_version_id + share_token.

Revision ID: i5e6f7a8b9c0
Revises: h4d5e6f7a8b9
Create Date: 2026-11-27 14:00:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = 'i5e6f7a8b9c0'
down_revision: Union[str, Sequence[str], None] = 'h4d5e6f7a8b9'
branch_labels = None
depends_on = None

def upgrade() -> None:
    with op.batch_alter_table('content_modules', schema=None) as batch_op:
        batch_op.add_column(sa.Column('published_version_id', sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            'fk_content_modules_published_version_id',
            'content_module_versions',
            ['published_version_id'],
            ['id'],
            use_alter=True,
        )
        batch_op.add_column(sa.Column('share_token', sa.String(64), nullable=True))
    # backfill published_version_id for already published modules
    op.execute("UPDATE content_modules SET published_version_id = current_version_id WHERE status = 'published' AND current_version_id IS NOT NULL")
    # unique index on share_token
    op.create_index('uq_content_modules_share_token', 'content_modules', ['share_token'], unique=True)

def downgrade() -> None:
    op.drop_index('uq_content_modules_share_token', table_name='content_modules')
    with op.batch_alter_table('content_modules', schema=None) as batch_op:
        batch_op.drop_column('share_token')
        batch_op.drop_column('published_version_id')