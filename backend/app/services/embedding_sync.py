"""Keeps menu embeddings current, so every available dish stays searchable."""
import logging

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.connection import SessionLocal
from app.database.models import MenuItem
from app.database.models.menu import MenuEmbedding
from app.llm.embeddings import EmbeddingService
from app.services.menu_service import build_embedding_text

logger = logging.getLogger(__name__)


def item_embedding_text(item: MenuItem) -> str:
    """Text a menu item's embedding is built from."""
    return build_embedding_text({
        "name": item.name,
        "description": item.description,
        "category": item.category,
        "allergens": item.allergens,
    })


def is_embedding_current(embedding: MenuEmbedding | None, text: str) -> bool:
    return (
        embedding is not None
        and embedding.embedded_text == text
        and embedding.model == settings.EMBEDDING_MODEL
    )


def count_items_needing_embedding(db: Session, cafe_id: str) -> int:
    """Count a cafe's dishes whose embedding is missing or out of date."""
    rows = db.execute(
        select(MenuItem, MenuEmbedding)
        .outerjoin(MenuEmbedding, MenuEmbedding.item_id == MenuItem.id)
        .where(MenuItem.cafe_id == cafe_id, MenuItem.deleted_at.is_(None))
    ).all()
    return sum(not is_embedding_current(emb, item_embedding_text(item)) for item, emb in rows)


def _mark_checked(db: Session, item_id: int) -> None:
    """Set created_at to updated_at, so the item counts as unchanged until its next update."""
    # updated_at is assigned to itself, otherwise its onupdate would move it ahead again.
    db.execute(
        update(MenuItem)
        .where(MenuItem.id == item_id)
        .values(created_at=MenuItem.updated_at, updated_at=MenuItem.updated_at)
    )


def sync_item_embedding(item_id: int) -> bool:
    """Re-embed an updated menu item. Runs in the background; returns True if saved."""
    try:
        with SessionLocal() as db:
            # Locked so a newer edit cannot be marked as checked without being looked at.
            item = db.get(MenuItem, item_id, with_for_update=True)
            # Equal timestamps mean there is no update left to check.
            if not item or item.deleted_at or item.updated_at == item.created_at:
                return False
            text = item_embedding_text(item)
            # Availability or price updates leave the text alone, so spare the API call.
            if is_embedding_current(db.get(MenuEmbedding, item_id), text):
                _mark_checked(db, item_id)
                db.commit()
                return False

        # No transaction is held open while waiting on the provider.
        service = EmbeddingService()
        try:
            vector = service.embed_documents([text])[0]
        finally:
            service.close()

        with SessionLocal() as db:
            # The row lock stops two background syncs inserting the same embedding.
            item = db.get(MenuItem, item_id, with_for_update=True)
            # A newer edit schedules its own sync, so drop a vector for outdated text.
            if not item or item.deleted_at or item_embedding_text(item) != text:
                return False
            embedding = db.get(MenuEmbedding, item_id)
            if embedding is None:
                db.add(MenuEmbedding(item_id=item_id, embedded_text=text,
                                     model=settings.EMBEDDING_MODEL, embedding=vector))
            else:
                embedding.embedded_text = text
                embedding.model = settings.EMBEDDING_MODEL
                embedding.embedding = vector
            _mark_checked(db, item_id)
            db.commit()
        return True
    except Exception:
        # The old embedding stays in place; scripts.generate_embeddings can retry later.
        logger.exception("Could not re-embed menu item %s.", item_id)
        return False
