"""Add in-cafe details (opening hours, Wi-Fi, parking and so on) to cafes.

Revision ID: b2d5e8f1a3c6
Revises: a1f4c7e9b2d0
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "b2d5e8f1a3c6"
down_revision: Union[str, Sequence[str], None] = "a1f4c7e9b2d0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("cafes", sa.Column("info", postgresql.JSONB(astext_type=sa.Text()), nullable=True))


def downgrade() -> None:
    op.drop_column("cafes", "info")
