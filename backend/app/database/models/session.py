from datetime import datetime
from uuid import UUID, uuid4
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
if TYPE_CHECKING:
    from app.database.models.chat import ChatMessage
    from app.database.models.cart import Cart
    from app.database.models.order import Order, OrderIdempotency
# ============================================================
# CUSTOMER SESSION
# ============================================================

class ChatSession(Base):
    __tablename__ = "sessions"

    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'completed', 'closed', 'expired')",
            name="ck_sessions_status",
        ),
        Index("ix_sessions_cafe_id", "cafe_id"),
    )

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    # Scope each customer session to a single cafe.
    cafe_id: Mapped[str] = mapped_column(
        ForeignKey("cafes.cafe_id"),
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(20),
        default="active",
        server_default=text("'active'"),
        nullable=False,
    )

    active_order_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("orders.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Diet and allergy answers, kept here so they survive a server restart.
    preferences: Mapped[dict | None] = mapped_column(
        JSONB(none_as_null=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    last_active: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    messages: Mapped[list["ChatMessage"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
    )

    cart: Mapped["Cart | None"] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        uselist=False,
    )

    orders: Mapped[list["Order"]] = relationship(
        back_populates="session",
        foreign_keys="[Order.session_id]",
    )

    idempotency_records: Mapped[list["OrderIdempotency"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
    )
