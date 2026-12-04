import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models import MenuItem

def create_menu_item(
    db: Session,
    *,
    cafe_id: str = "CAFE001",
    name: str,
    description: str,
    price: Decimal,
    content_hash: str,
    **optional_fields,
) -> MenuItem:
    """Create and persist a menu item."""

    item = MenuItem(
        cafe_id=cafe_id,
        name=name,
        description=description,
        price=price,
        content_hash=content_hash,
        **optional_fields,
    )

    try:
        db.add(item)
        db.commit()
        # After committing, refreshing retrieves the latest database values, including generated IDs and server-generated timestamps.
        db.refresh(item)
        return item

    except IntegrityError:
        # Suppose we attempt to create a menu item with a duplicate active name. PostgreSQL rejects the insertion.
        #The session is then in a failed transaction state. rollback() resets it so it can be used again.
        db.rollback()
        raise


def get_menu_item(db: Session, item_id: int) -> MenuItem | None:
    """Retrieve one active menu item by ID."""

    statement = select(MenuItem).where(
        MenuItem.id == item_id,
        MenuItem.deleted_at.is_(None),
    )

    return db.scalar(statement)


def get_all_menu_items(db: Session) -> list[MenuItem]:
    """Retrieve all active menu items."""

    statement = (
        select(MenuItem)
        .where(MenuItem.deleted_at.is_(None))
        .order_by(MenuItem.name)
    )

    return list(db.scalars(statement).all())


def get_cafe_menu_summary(db: Session, cafe_id: str) -> list[dict]:
    """Return the customer-facing fields of all non-deleted items of a cafe."""
    statement = (
        select(
            MenuItem.id, MenuItem.name, MenuItem.price, MenuItem.is_available, MenuItem.allergens,
            MenuItem.description, MenuItem.category, MenuItem.diet_label, MenuItem.inferred_fields,
        )
        .where(
            MenuItem.cafe_id == cafe_id,
            MenuItem.deleted_at.is_(None),
        )
        .order_by(MenuItem.name)
    )
    rows = db.execute(statement).all()
    return [dict(row._mapping) for row in rows]


def update_menu_item(
    db: Session,
    item_id: int,
    updates: dict,
) -> MenuItem | None:
    """Update an existing active menu item."""

    item = get_menu_item(db, item_id)

    if item is None:
        return None

    allowed_fields = {
        "name",
        "description",
        "price",
        "category",
        "image_url",
        "diet_label",
        "diet_reason",
        "allergens",
        "is_available",
        "inferred_fields",
        "needs_review",
        "content_hash",
    }

    invalid_fields = set(updates) - allowed_fields

    if invalid_fields:
        raise ValueError(
            f"Invalid update fields: {invalid_fields}"
        )

    for field, value in updates.items():
        setattr(item, field, value)

    try:
        db.commit()
        db.refresh(item)
        return item

    except IntegrityError:
        db.rollback()
        raise


def soft_delete_menu_item(
    db: Session,
    item_id: int,
) -> bool:
    """Soft-delete a menu item without physically removing it."""

    item = get_menu_item(db, item_id)

    if item is None:
        return False

    item.deleted_at = datetime.now(timezone.utc)
    item.is_available = False

    db.commit()

    return True


def normalize_optional_list(value) -> list[str]:
    """
    Normalize optional list fields such as ingredients and allergens.

    Handles None, empty lists, empty dictionaries, and empty strings.
    """

    if value is None:
        return []

    if isinstance(value, dict):
        if not value:
            return []

        raise ValueError(
            "Expected a list, received a non-empty dictionary."
        )

    if isinstance(value, str):
        value = value.strip()

        if value in {"", "{}", "[]"}:
            return []

        # Support comma-separated strings.
        return [
            part.strip()
            for part in value.split(",")
            if part.strip()
        ]

    if isinstance(value, (list, tuple, set)):
        return [
            str(item).strip()
            for item in value
            if item is not None and str(item).strip()
        ]

    raise ValueError(
        f"Unsupported list field type: {type(value).__name__}"
    )


def build_embedding_text(item: dict) -> str:
    """
    Build the semantic text representation of a menu item.

    Missing optional values are represented as 'Not specified'.
    This function must remain consistent between menu ingestion
    and embedding generation.
    """

    name = str(item.get("name") or "").strip()
    description = str(item.get("description") or "").strip()

    if not name:
        raise ValueError("Menu item name cannot be empty.")

    if not description:
        raise ValueError(
            f"Description is missing for menu item: {name}"
        )

    category = item.get("category") or "Not specified"

    allergens = normalize_optional_list(
        item.get("allergens")
    )

    # Exclude price, availability, url, and diet_label so only semantic text changes trigger re-embedding.
    return (
        f"Name: {name}\n"
        f"Category: {category}\n"
        f"Description: {description}\n"
        f"Allergens: {', '.join(allergens) or 'Not specified'}"
    )


def calculate_content_hash(item: dict) -> str:
    """
    Generate a stable SHA-256 hash of the semantic menu content.
    """

    content = build_embedding_text(item)

    return hashlib.sha256(
        content.encode("utf-8")
    ).hexdigest()
