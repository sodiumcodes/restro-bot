"""Tests for cafe-scoped retrieval filters: diet and allergens run in SQL with word boundaries."""
import pytest
from sqlalchemy.dialects import postgresql
from app.llm import retrieval


def _sql(conditions) -> str:
    return " AND ".join(str(c.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})) for c in conditions)


def test_base_filters_without_preferences():
    base = retrieval.build_menu_filters(cafe_id="CAFE001", dietary_preference="no_preference", allergens=[])
    assert len(base) == 3


def test_diet_preference_filters_in_sql():
    sql = _sql(retrieval.build_menu_filters(cafe_id="CAFE001", dietary_preference="egg", allergens=[]))
    assert "diet_label IN ('veg', 'egg')" in sql or "diet_label IN ('egg', 'veg')" in sql
    # Legacy hyphenated input is still understood.
    assert len(retrieval.build_menu_filters("CAFE001", "non-veg", [])) == 4
    with pytest.raises(ValueError, match="Unsupported dietary preference"):
        retrieval.build_menu_filters("CAFE001", "keto", [])


def test_allergen_filters_use_word_boundaries_and_aliases():
    pattern = retrieval.allergen_regex(["Dairy"])
    assert pattern.startswith(r"\m(") and pattern.endswith(r")s?\M")
    assert "ghee" in pattern and "paneer" in pattern

    # Nuts and peanuts are avoided together.
    nut_pattern = retrieval.allergen_regex(["peanuts"])
    assert "peanut" in nut_pattern and "cashew" in nut_pattern

    filters = retrieval.build_menu_filters("CAFE001", "no_preference", ["milk"])
    assert len(filters) == 5  # base 3 + allergens column + description

    assert retrieval.allergen_regex([]) is None
    assert retrieval.allergen_regex([" ", ""]) is None


def test_retrieve_rejects_empty_query_and_wrong_dimension(monkeypatch):
    class FakeEmbeddingService:
        def embed_query(self, query):
            return [0.1, 0.2]

        def close(self):
            pass

    monkeypatch.setattr(retrieval.settings, "EMBEDDING_DIM", 384)
    monkeypatch.setattr(retrieval, "EmbeddingService", FakeEmbeddingService)
    retriever = retrieval.MenuRetriever()
    assert retriever.top_k == retrieval.settings.RETRIEVAL_TOP_K

    with pytest.raises(ValueError, match="query cannot be empty"):
        retriever.retrieve("veg", [], "   ", cafe_id="CAFE001")
    with pytest.raises(ValueError, match="dimension does not match"):
        retriever.retrieve("veg", [], "spicy food", cafe_id="CAFE001")
