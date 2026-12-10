"""Shared diet and allergen vocabulary used by ingestion, retrieval and the chat graph."""
import re
from typing import Iterable, Literal, get_args

DietLabel = Literal["veg", "non_veg", "egg", "unclear"]
DietaryPreference = Literal["veg", "non_veg", "egg", "no_preference"]

DIET_LABELS: set[str] = set(get_args(DietLabel))
DIETARY_PREFERENCES: set[str] = set(get_args(DietaryPreference))

# Stored diet labels each preference may see. "unclear" is hidden once a preference is set.
ALLOWED_DIET_LABELS: dict[str, set[str]] = {
    "veg": {"veg"},
    "egg": {"veg", "egg"},
    "non_veg": {"veg", "egg", "non_veg"},
}

DIETARY_QUESTION_OPTIONS: list[tuple[str, str]] = [
    ("Vegetarian", "veg"),
    ("Non-Vegetarian", "non_veg"),
    ("Egg", "egg"),
    ("No Preference", "no_preference"),
]

# Canonical allergen -> words that signal it in menu text (singular; a trailing "s" also matches).
ALLERGEN_KEYWORDS: dict[str, set[str]] = {
    "milk": {"milk", "dairy", "lactose", "ghee", "curd", "yogurt", "butter", "cream", "paneer", "cheese"},
    "tree nuts": {"tree nut", "nut", "cashew", "almond", "walnut", "pistachio", "hazelnut", "pecan", "macadamia"},
    "peanuts": {"peanut"},
    "gluten": {"gluten", "wheat", "semolina", "rava", "maida"},
    "egg": {"egg"},
    "soy": {"soy", "soya", "soybean"},
    "sesame": {"sesame", "tahini"},
    "shellfish": {"shellfish", "prawn", "shrimp", "crab", "lobster"},
}

# Customers who name either kind of nut avoid both; the two are often confused.
RELATED_ALLERGENS: dict[str, set[str]] = {
    "tree nuts": {"peanuts"},
    "peanuts": {"tree nuts"},
}

ALLERGY_QUESTION_OPTIONS: list[tuple[str, str]] = [
    ("Dairy / Milk", "milk"),
    ("Gluten", "gluten"),
    ("Peanuts", "peanuts"),
    ("Tree Nuts", "tree nuts"),
    ("Egg", "egg"),
    ("Soy", "soy"),
    ("None", "none"),
]


def normalize_dietary_preference(value: object) -> str | None:
    """Map free-form input ("Non-Veg", "no preference") to a DietaryPreference, or None if unknown."""
    if not isinstance(value, str):
        return None
    norm = value.strip().casefold().replace("-", "_").replace(" ", "_")
    return norm if norm in DIETARY_PREFERENCES else None


def _singular(word: str) -> str:
    w = word.strip().casefold()
    return w[:-1] if w.endswith("s") and len(w) > 3 else w


_WORD_TO_ALLERGEN: dict[str, str] = {
    _singular(word): name
    for name, words in ALLERGEN_KEYWORDS.items()
    for word in words | {name}
}


def canonical_allergens(values: Iterable[str] | None) -> set[str]:
    """Map declared allergen words ("Dairy", "nuts, Eggs") to canonical names; unknown words are kept as-is."""
    result: set[str] = set()
    for raw in values or []:
        for part in str(raw).split(","):
            word = _singular(part)
            if word:
                result.add(_WORD_TO_ALLERGEN.get(word, word))
    return result


def keywords_for(allergens: set[str]) -> set[str]:
    """All text keywords that signal any of the given canonical allergens."""
    keywords: set[str] = set()
    for name in allergens:
        keywords |= ALLERGEN_KEYWORDS.get(name, {name})
    return keywords


def avoid_set(declared: Iterable[str] | None) -> set[str]:
    """Canonical allergens a customer should avoid, including related ones."""
    names = canonical_allergens(declared)
    for name in list(names):
        names |= RELATED_ALLERGENS.get(name, set())
    return names


def text_mentions(text: str | None, keywords: Iterable[str]) -> list[str]:
    """Keywords found in text as whole words (so "nut" never matches "coconut")."""
    lowered = (text or "").casefold()
    return sorted(kw for kw in keywords if re.search(rf"\b{re.escape(kw)}s?\b", lowered))


def has_allergen_conflict(
    item_allergens: Iterable[str] | None,
    description: str | None,
    declared: Iterable[str] | None,
) -> bool:
    """True if an item's listed allergens or description mention anything the customer declared."""
    avoid = avoid_set(declared)
    if not avoid:
        return False
    if canonical_allergens(item_allergens) & avoid:
        return True
    return bool(text_mentions(description, keywords_for(avoid)))


def undeclared_allergen_mentions(description: str, allergens: Iterable[str] | None) -> list[str]:
    """Keywords in a description whose allergen is missing from the item's allergens list (for staff review)."""
    declared = canonical_allergens(allergens)
    found: set[str] = set()
    for name, words in ALLERGEN_KEYWORDS.items():
        if name not in declared:
            found.update(text_mentions(description, words))
    return sorted(found)
