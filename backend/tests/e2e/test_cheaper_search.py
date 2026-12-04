"""End-to-end: a price limit is applied in the database search. Embeddings are faked."""
from decimal import Decimal

import pytest

from app.core.config import settings
from app.database.models import MenuItem
from app.database.models.menu import MenuEmbedding
from app.llm import retrieval

pytestmark = pytest.mark.e2e


class _FakeEmbeddingService:
    def embed_query(self, query):
        return [1.0] + [0.0] * (settings.EMBEDDING_DIM - 1)

    def close(self):
        pass


def test_only_dishes_below_the_limit_are_found(db_session, monkeypatch):
    monkeypatch.setattr(retrieval, "EmbeddingService", _FakeEmbeddingService)
    for item in db_session.query(MenuItem).all():
        db_session.add(MenuEmbedding(item_id=item.id, embedded_text=item.name, model=settings.EMBEDDING_MODEL,
                                     embedding=_FakeEmbeddingService().embed_query("")))
    db_session.commit()

    found = retrieval.MenuRetriever(top_k=5).retrieve(
        "no-preference", "none", [], "food", cafe_id="CAFE001", max_price=Decimal("220.00"))

    # Strictly cheaper; the unavailable Cold Coffee stays hidden.
    assert [i["name"] for i in found] == ["Brownie"]
