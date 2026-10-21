"""chat_history.plan_json stores whole lesson-plan documents

Revision ID: d9a4c1e7b6f2
Revises: 50b0b496d205
Create Date: 2026-10-21 11:05:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd9a4c1e7b6f2'
down_revision: Union[str, Sequence[str], None] = '50b0b496d205'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('chat_history', schema=None) as batch_op:
        batch_op.add_column(sa.Column('plan_json', sa.Text(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('chat_history', schema=None) as batch_op:
        batch_op.drop_column('plan_json')
