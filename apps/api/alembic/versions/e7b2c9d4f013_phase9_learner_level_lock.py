"""phase 9: learner-controlled proficiency level

Revision ID: e7b2c9d4f013
Revises: d4f8a1c6b920
Create Date: 2026-10-17 09:15:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e7b2c9d4f013'
down_revision: Union[str, Sequence[str], None] = 'd4f8a1c6b920'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # --- a level the learner chose themselves is pinned against the adaptive engine ---
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                'level_locked', sa.Boolean(), nullable=False, server_default=sa.false()
            )
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('level_locked')
