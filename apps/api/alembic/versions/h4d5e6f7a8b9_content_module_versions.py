"""content_module_versions + current_version_id.

Revision ID: h4d5e6f7a8b9
Revises: g3c4d5e6f7a8
Create Date: 2026-11-27 12:00:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = 'h4d5e6f7a8b9'
down_revision: Union[str, Sequence[str], None] = 'g3c4d5e6f7a8'
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.create_table(
        'content_module_versions',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('module_id', sa.Integer(), sa.ForeignKey('content_modules.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('version_number', sa.Integer(), nullable=False),
        sa.Column('artifact_json', sa.Text(), nullable=True),
        sa.Column('description', sa.String(500), nullable=True),
        sa.Column('created_by', sa.Integer(), sa.ForeignKey('users.id'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('module_id', 'version_number', name='uq_module_version'),
    )
    with op.batch_alter_table('content_modules', schema=None) as batch_op:
        batch_op.add_column(sa.Column('current_version_id', sa.Integer(), nullable=True))
        # Named + use_alter so SQLite's batch recreate can carry the constraint
        # (an unnamed inline FK makes Alembic raise "Constraint must have a name").
        batch_op.create_foreign_key(
            'fk_content_modules_current_version_id',
            'content_module_versions',
            ['current_version_id'],
            ['id'],
            use_alter=True,
        )

def downgrade() -> None:
    with op.batch_alter_table('content_modules', schema=None) as batch_op:
        batch_op.drop_column('current_version_id')
    op.drop_table('content_module_versions')