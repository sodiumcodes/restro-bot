"""Tests for the shared diet and allergen vocabulary."""
from app.core import dietary


def test_dietary_preference_normalization():
    assert dietary.normalize_dietary_preference("Non-Veg") == "non_veg"
    assert dietary.normalize_dietary_preference("no preference") == "no_preference"
    assert dietary.normalize_dietary_preference("keto") is None
    assert dietary.normalize_dietary_preference(None) is None


def test_canonical_allergens_map_aliases():
    assert dietary.canonical_allergens(["Dairy", "nuts, Eggs"]) == {"milk", "tree nuts", "egg"}
    assert dietary.canonical_allergens(["Peanuts"]) == {"peanuts"}
    assert dietary.canonical_allergens(["fish"]) == {"fish"}  # unknown words kept as-is
    assert dietary.canonical_allergens(None) == set()


def test_conflict_uses_aliases_and_word_boundaries():
    # Declared "dairy" conflicts with an item that lists "milk" (the old exact match missed this).
    assert dietary.has_allergen_conflict(["milk"], "", ["dairy"]) is True
    # Blank allergens still checked through the description.
    assert dietary.has_allergen_conflict(None, "Mini idlis tossed in ghee and podi", ["milk"]) is True
    # Nuts and peanuts are avoided together.
    assert dietary.has_allergen_conflict(["Peanut"], "Crisp salad", ["nuts"]) is True
    # Whole words only: coconut is not a nut.
    assert dietary.has_allergen_conflict(None, "Coconut chutney", ["nuts"]) is False
    assert dietary.has_allergen_conflict(["milk"], "Paneer", []) is False


def test_undeclared_allergen_mentions_for_staff_review():
    assert dietary.undeclared_allergen_mentions("Steamed idli with ghee", None) == ["ghee"]
    assert dietary.undeclared_allergen_mentions("Steamed idli with ghee", ["Dairy"]) == []
    assert dietary.undeclared_allergen_mentions("Walnut brownie", ["milk"]) == ["walnut"]
