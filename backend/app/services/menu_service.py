"""Semantic text and content hash for menu items. Shared by ingestion, staff review and embedding generation."""
import hashlib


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
