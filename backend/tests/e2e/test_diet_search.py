"""End-to-end: the diet filter applies before the nearest dishes are picked. Embeddings are faked."""
import pytest
from sqlalchemy import event, text

from app.core.config import settings
from app.database.connection import engine
from app.database.models import MenuItem
from app.database.models.menu import MenuEmbedding
from app.llm import retrieval

pytestmark = pytest.mark.e2e


def _vector(x: float, y: float) -> list[float]:
    return [x, y] + [0.0] * (settings.EMBEDDING_DIM - 2)


class _FakeEmbeddingService:
    def embed_query(self, query):
        return _vector(1, 0)

    def close(self):
        pass


@pytest.fixture
def forced_vector_index():
    """Make PostgreSQL use the HNSW index even for a small test menu."""
    def force(conn, cursor, statement, params, context, executemany):
        if "<=>" in statement:
            cursor.execute("SET LOCAL enable_seqscan = off")
            cursor.execute("SET LOCAL enable_sort = off")

    event.listen(engine, "before_cursor_execute", force)
    yield
    event.remove(engine, "before_cursor_execute", force)


# More closer meat dishes than the index examines in one pass (40).
@pytest.mark.parametrize("meat_dishes", [20, 300])
def test_vegetarians_get_results_when_meat_dishes_rank_higher(db_session, monkeypatch, forced_vector_index, meat_dishes):
    monkeypatch.setattr(retrieval, "EmbeddingService", _FakeEmbeddingService)

    def add(item_id, name, diet, vector):
        db_session.add(MenuItem(id=item_id, cafe_id="CAFE001", name=name, description="Tasty", price=100,
                                diet_label=diet, content_hash=name))
        db_session.flush()
        db_session.add(MenuEmbedding(item_id=item_id, embedded_text=name,
                                     model=settings.EMBEDDING_MODEL, embedding=vector))

    for n in range(meat_dishes):
        add(100 + n, f"Chicken {n}", "non_veg", _vector(1, n / 1000))
    add(1000, "Veg Bowl", "veg", _vector(0.1, 1))
    add(1001, "Mystery Plate", "unclear", _vector(1, 0))
    db_session.commit()
    db_session.execute(text("ANALYZE"))
    db_session.commit()

    retriever = retrieval.MenuRetriever(top_k=3)
    found = retriever.retrieve("veg", "none", [], "something filling", cafe_id="CAFE001")
    assert [i["name"] for i in found] == ["Veg Bowl"]
