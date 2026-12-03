"""Schemas for staff authentication, order management, availability, and review."""
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class StaffLoginRequest(BaseModel):
    """Credentials for per-cafe staff JWT login."""

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class StaffLoginResponse(BaseModel):
    """JWT access token and cafe scope returned on staff login."""

    access_token: str
    token_type: str = "bearer"
    cafe_id: str
    username: str


class OrderStatusUpdate(BaseModel):
    """Schema for updating an order's lifecycle status."""

    status: Literal["placed", "preparing", "ready", "completed"]


class ItemAvailabilityUpdate(BaseModel):
    """Schema for toggling a menu item's availability."""

    is_available: bool


class MenuItemReviewUpdate(BaseModel):
    """Schema for confirming or correcting inferred fields and clearing needs_review."""

    allergens: list[str] | None = None
    diet_label: Literal["veg", "non_veg", "egg", "unclear"] | None = None
    diet_reason: str | None = None
    category: str | None = None
    needs_review: bool = False


class MenuItemStaffResponse(BaseModel):
    """Staff view of a menu item including availability and inferred diet metadata."""

    model_config = ConfigDict(from_attributes=True)
    id: int
    cafe_id: str
    name: str
    description: str | None = None
    price: Decimal
    category: str | None = None
    image_url: str | None = None
    diet_label: str = "unclear"
    diet_reason: str | None = None
    allergens: list[str] | None = None
    is_available: bool
    inferred_fields: list[str] = Field(default_factory=list)
    needs_review: bool
