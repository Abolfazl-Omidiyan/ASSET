"""attempts.is_correct becomes a real boolean

Revision ID: b2e8f7a3c520
Revises: e7b2c9d4f013
Create Date: 2026-10-18 19:40:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b2e8f7a3c520'
down_revision: Union[str, Sequence[str], None] = 'e7b2c9d4f013'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # The ORM calls is_correct a bool, but the initial schema declared an
    # INTEGER. Postgres rejects ``is_correct IS TRUE`` for an int column, so
    # every analytics query fails on server databases. Cast the stored 0/1
    # values to true/false; SQLite batch-recreates the table with the same
    # result (type affinity lets it keep working both ways there).
    with op.batch_alter_table('attempts', schema=None) as batch_op:
        batch_op.alter_column(
            'is_correct',
            existing_type=sa.Integer(),
            type_=sa.Boolean(),
            existing_nullable=False,
            postgresql_using='is_correct::boolean',
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('attempts', schema=None) as batch_op:
        batch_op.alter_column(
            'is_correct',
            existing_type=sa.Boolean(),
            type_=sa.Integer(),
            existing_nullable=False,
            postgresql_using='is_correct::int',
        )
