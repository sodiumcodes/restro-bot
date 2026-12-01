"""Add multi-cafe tables, cafe scoping, image_url, and diet_label.

Revision ID: 9e0f1a2b3c4d
Revises: 8d9e0f1a2b3c
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "9e0f1a2b3c4d"
down_revision: Union[str, Sequence[str], None] = "8d9e0f1a2b3c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "cafes",
        sa.Column("cafe_id", sa.Text(), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("tagline", sa.Text(), nullable=True),
        sa.Column("cuisine", sa.Text(), nullable=True),
        sa.Column("location", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "staff_users",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("cafe_id", sa.Text(), sa.ForeignKey("cafes.cafe_id", ondelete="CASCADE"), nullable=False),
        sa.Column("username", sa.Text(), unique=True, nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    # Reset old single-cafe menu rows; order_items keep their snapshots via ON DELETE SET NULL.
    op.execute("DELETE FROM menu_embeddings")
    op.execute("DELETE FROM menu_items")
    op.drop_index("uq_menu_items_active_name", table_name="menu_items")
    for ck in ("ck_menu_items_veg_type", "ck_menu_items_spice_level", "ck_menu_items_prep_time"):
        op.drop_constraint(ck, "menu_items", type_="check")
    for col in ("veg_type", "spice_level", "prep_time_minutes", "ingredients"):
        op.drop_column("menu_items", col)
    op.add_column("menu_items", sa.Column("cafe_id", sa.Text(), sa.ForeignKey("cafes.cafe_id", ondelete="CASCADE"), nullable=False))
    op.add_column("menu_items", sa.Column("image_url", sa.Text(), nullable=True))
    op.add_column("menu_items", sa.Column("diet_label", sa.Text(), server_default=sa.text("'unclear'"), nullable=False))
    op.add_column("menu_items", sa.Column("diet_reason", sa.Text(), nullable=True))
    op.create_check_constraint("ck_menu_items_diet_label", "menu_items", "diet_label IN ('veg', 'non_veg', 'egg', 'unclear')")
    op.create_index("uq_menu_items_cafe_active_name", "menu_items", ["cafe_id", "name"], unique=True, postgresql_where=sa.text("deleted_at IS NULL"))
    op.add_column("sessions", sa.Column("cafe_id", sa.Text(), sa.ForeignKey("cafes.cafe_id"), nullable=False))
    op.create_index("ix_sessions_cafe_id", "sessions", ["cafe_id"])
    op.add_column("orders", sa.Column("cafe_id", sa.Text(), sa.ForeignKey("cafes.cafe_id", ondelete="SET NULL"), nullable=True))
    op.add_column("orders", sa.Column("cafe_name", sa.Text(), nullable=True))
    op.create_index("ix_orders_cafe_created", "orders", ["cafe_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_orders_cafe_created", table_name="orders")
    op.drop_column("orders", "cafe_name")
    op.drop_column("orders", "cafe_id")
    op.drop_index("ix_sessions_cafe_id", table_name="sessions")
    op.drop_column("sessions", "cafe_id")
    op.drop_index("uq_menu_items_cafe_active_name", table_name="menu_items")
    op.drop_constraint("ck_menu_items_diet_label", "menu_items", type_="check")
    for col in ("diet_reason", "diet_label", "image_url", "cafe_id"):
        op.drop_column("menu_items", col)
    op.add_column("menu_items", sa.Column("veg_type", sa.Text(), nullable=True))
    op.add_column("menu_items", sa.Column("spice_level", sa.Text(), nullable=True))
    op.add_column("menu_items", sa.Column("prep_time_minutes", sa.Integer(), nullable=True))
    op.add_column("menu_items", sa.Column("ingredients", postgresql.ARRAY(sa.Text()), nullable=True))
    op.create_check_constraint("ck_menu_items_veg_type", "menu_items", "veg_type IN ('veg', 'non-veg', 'vegan', 'egg')")
    op.create_check_constraint("ck_menu_items_spice_level", "menu_items", "spice_level IN ('none', 'mild', 'medium', 'hot')")
    op.create_check_constraint("ck_menu_items_prep_time", "menu_items", "prep_time_minutes >= 0")
    op.create_index("uq_menu_items_active_name", "menu_items", ["name"], unique=True, postgresql_where=sa.text("deleted_at IS NULL"))
    op.drop_table("staff_users")
    op.drop_table("cafes")
