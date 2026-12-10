"""Add cancelled_at column and cancelled order status.

Revision ID: 8d9e0f1a2b3c
Revises: 7c8d9e0f1a2b
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "8d9e0f1a2b3c"
down_revision: Union[str, Sequence[str], None] = "7c8d9e0f1a2b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "orders",
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.drop_constraint("ck_orders_status", "orders", type_="check")
    op.create_check_constraint(
        "ck_orders_status",
        "orders",
        "status IN ('placed', 'preparing', 'ready', 'completed', 'cancelled')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_orders_status", "orders", type_="check")
    op.create_check_constraint(
        "ck_orders_status",
        "orders",
        "status IN ('placed', 'preparing', 'ready', 'completed')",
    )
    op.drop_column("orders", "cancelled_at")
