from datetime import datetime
from sqlalchemy import DateTime, ForeignKey, Integer, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class Cafe(Base):
    """Represents a cafe tenant with its display metadata."""

    __tablename__ = "cafes"

    cafe_id: Mapped[str] = mapped_column(
        Text,
        primary_key=True,
    )

    name: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    tagline: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    cuisine: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    location: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # Details a seated customer asks about: opening hours, Wi-Fi, parking and so on.
    info: Mapped[dict | None] = mapped_column(
        JSONB(none_as_null=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


class StaffUser(Base):
    """Staff account scoped to a single cafe for JWT login."""

    __tablename__ = "staff_users"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        autoincrement=True,
    )

    cafe_id: Mapped[str] = mapped_column(
        ForeignKey("cafes.cafe_id", ondelete="CASCADE"),
        nullable=False,
    )

    username: Mapped[str] = mapped_column(
        Text,
        unique=True,
        nullable=False,
    )

    password_hash: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
