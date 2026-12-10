"""Menu data helpers: the cafe menu summary used by chat, and the semantic text and content hash
shared by ingestion, staff review and embedding generation."""
import hashlib
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import MenuItem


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



def build_embedding_text(item: dict) -> str:
    """
    Build the semantic text representation of a menu item.

    Missing optional values are written as 'Not specified'. This must stay identical
    between ingestion and embedding generation, or every item gets re-embedded.
    """
    name = str(item.get("name") or "").strip()
    description = str(item.get("description") or "").strip()

    if not name:
        raise ValueError("Menu item name cannot be empty.")
    if not description:
        raise ValueError(f"Description is missing for menu item: {name}")

    category = item.get("category") or "Not specified"
    allergens = [str(a).strip() for a in item.get("allergens") or [] if a and str(a).strip()]

    # Price, availability, url and diet_label are left out so only semantic changes trigger re-embedding.
    return (
        f"Name: {name}\n"
        f"Category: {category}\n"
        f"Description: {description}\n"
        f"Allergens: {', '.join(allergens) or 'Not specified'}"
    )


def calculate_content_hash(item: dict) -> str:
    """Stable SHA-256 hash of the semantic menu content."""
    return hashlib.sha256(build_embedding_text(item).encode("utf-8")).hexdigest()
