"""Drop sessions.active_order_id, which was only ever set to NULL.

Revision ID: 0a7c4e9b2d16
Revises: b2d5e8f1a3c6
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "0a7c4e9b2d16"
down_revision: Union[str, Sequence[str], None] = "b2d5e8f1a3c6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint("sessions_active_order_id_fkey", "sessions", type_="foreignkey")
    op.drop_column("sessions", "active_order_id")


def downgrade() -> None:
    op.add_column("sessions", sa.Column("active_order_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "sessions_active_order_id_fkey",
        "sessions",
        "orders",
        ["active_order_id"],
        ["id"],
        ondelete="SET NULL",
    )
