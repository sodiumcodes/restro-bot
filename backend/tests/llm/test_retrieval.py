"""Tests for cafe-scoped retrieval, SQL hard filters, allergen matching, and diet filtering."""
import pytest
from app.llm import retrieval


def test_build_menu_filters_base_and_allergens():
    base = retrieval.build_menu_filters(cafe_id="CAFE001", allergy_status="none", allergens=[])
    assert len(base) == 3

    with_alg = retrieval.build_menu_filters(cafe_id="CAFE001", allergy_status="has_allergies", allergens=[" Nuts ", "DAIRY", ""])
    assert len(with_alg) > 4

    with pytest.raises(ValueError, match="Specific allergens are required"):
        retrieval.build_menu_filters(cafe_id="CAFE001", allergy_status="has_allergies", allergens=[" ", ""])

    with pytest.raises(ValueError, match="Allergy status"):
        retrieval.build_menu_filters(cafe_id="CAFE001", allergy_status="invalid", allergens=[])


def test_allergen_normalization_and_keyword_conflict():
    tokens = retrieval.normalize_allergens(["Peanuts,  Milk "])
    assert "peanut" in tokens and "nut" in tokens and "milk" in tokens and "dairy" in tokens

    # Description keyword conflict triggers even when allergens column is None (blank)
    assert retrieval.has_allergen_conflict(None, "Mini idlis tossed in ghee and podi", retrieval.normalize_allergens(["milk"])) is True
    assert retrieval.has_allergen_conflict(["Peanut"], "Crisp salad", retrieval.normalize_allergens(["nuts"])) is True
    assert retrieval.has_allergen_conflict(None, "Steamed idli with sambar", retrieval.normalize_allergens(["nuts"])) is False


def test_filter_by_diet_label():
    items = [
        {"name": "Idli", "diet_label": "veg"},
        {"name": "Omelette", "diet_label": "egg"},
        {"name": "Chicken", "diet_label": "non_veg"},
        {"name": "Mystery", "diet_label": "unclear"},
    ]
    assert [i["name"] for i in filter_items(items, "veg")] == ["Idli"]
    assert [i["name"] for i in filter_items(items, "egg")] == ["Idli", "Omelette"]
    assert [i["name"] for i in filter_items(items, "non-veg")] == ["Idli", "Omelette", "Chicken"]
    assert len(filter_items(items, "no-preference")) == 4
    with pytest.raises(ValueError, match="Unsupported dietary preference"):
        filter_items(items, "keto")


def filter_items(items, pref):
    return retrieval.filter_by_diet_label(items, pref)


def test_retrieve_rejects_empty_query_and_wrong_dimension(monkeypatch):
    class FakeEmbeddingService:
        def embed_query(self, query):
            return [0.1, 0.2]

        def close(self):
            pass

    monkeypatch.setattr(retrieval.settings, "EMBEDDING_DIM", 384)
    monkeypatch.setattr(retrieval, "EmbeddingService", FakeEmbeddingService)
    retriever = retrieval.MenuRetriever()

    with pytest.raises(ValueError, match="query cannot be empty"):
        retriever.retrieve("veg", "none", [], "   ", cafe_id="CAFE001")
    with pytest.raises(ValueError, match="dimension does not match"):
        retriever.retrieve("veg", "none", [], "spicy food", cafe_id="CAFE001")
