"""Tests for the semantic text and content hash shared by ingestion and embedding generation."""
import pytest
from app.services import menu_service


def test_embedding_text_format_is_stable():
    text = menu_service.build_embedding_text(
        {"name": "Idli", "category": "Tiffin", "description": "Steamed rice cake", "allergens": ["milk", " gluten "]}
    )
    assert text == "Name: Idli\nCategory: Tiffin\nDescription: Steamed rice cake\nAllergens: milk, gluten"


def test_blank_optional_fields_say_not_specified():
    text = menu_service.build_embedding_text({"name": "Tea", "description": "Hot tea", "category": None, "allergens": None})
    assert "Category: Not specified" in text and "Allergens: Not specified" in text


def test_missing_name_or_description_rejected():
    with pytest.raises(ValueError):
        menu_service.build_embedding_text({"name": "", "description": "x"})
    with pytest.raises(ValueError):
        menu_service.build_embedding_text({"name": "Tea", "description": " "})
