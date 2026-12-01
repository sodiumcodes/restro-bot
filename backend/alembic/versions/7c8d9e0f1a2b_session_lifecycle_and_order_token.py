"""Add session status, active_order_id, and order access_token with nullable session FK.

Revision ID: 7c8d9e0f1a2b
Revises: b2179f80f306
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "7c8d9e0f1a2b"
down_revision: Union[str, Sequence[str], None] = "b2179f80f306"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Add status and active_order_id to sessions table
    op.add_column(
        "sessions",
        sa.Column("status", sa.String(length=20), server_default=sa.text("'active'"), nullable=False),
    )
    op.create_check_constraint(
        "ck_sessions_status",
        "sessions",
        "status IN ('active', 'completed', 'closed', 'expired')",
    )

    # 2. Add access_token to orders and make session_id nullable with ondelete SET NULL
    op.add_column(
        "orders",
        sa.Column("access_token", sa.Text(), server_default=sa.text("''"), nullable=False),
    )

    # Drop existing FK on orders.session_id and recreate with ondelete SET NULL
    op.drop_constraint("orders_session_id_fkey", "orders", type_="foreignkey")
    op.alter_column("orders", "session_id", existing_type=sa.dialects.postgresql.UUID(as_uuid=True), nullable=True)
    op.create_foreign_key(
        "orders_session_id_fkey",
        "orders",
        "sessions",
        ["session_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # 3. Add active_order_id to sessions with FK to orders.id
    op.add_column(
        "sessions",
        sa.Column("active_order_id", sa.Integer(), nullable=True),
    )
    op.create_foreign_key(
        "sessions_active_order_id_fkey",
        "sessions",
        "orders",
        ["active_order_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("sessions_active_order_id_fkey", "sessions", type_="foreignkey")
    op.drop_column("sessions", "active_order_id")

    op.drop_constraint("orders_session_id_fkey", "orders", type_="foreignkey")
    op.create_foreign_key(
        "orders_session_id_fkey",
        "orders",
        "sessions",
        ["session_id"],
        ["id"],
    )
    op.alter_column("orders", "session_id", existing_type=sa.dialects.postgresql.UUID(as_uuid=True), nullable=False)
    op.drop_column("orders", "access_token")

    op.drop_constraint("ck_sessions_status", "sessions", type_="check")
    op.drop_column("sessions", "status")
