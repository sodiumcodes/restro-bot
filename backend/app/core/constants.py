"""
Application-wide constants and session defaults for Cafe Chatbot.
"""

from typing import Literal

# Sensible defaults for unconfigured customer sessions
DEFAULT_DIETARY_PREFERENCE: Literal["no-preference", "veg", "non-veg", "egg"] = "no-preference"
DEFAULT_ALLERGY_STATUS: Literal["unknown", "none", "has_allergies"] = "unknown"
DEFAULT_ALLERGENS: list[str] = []
DEFAULT_ALLERGENS_CONFIRMED: bool = False
DEFAULT_DIETARY_ASKED: bool = False
DEFAULT_ALLERGENS_ASKED: bool = False

# Real menu allergen values from data/menu.xlsx
MENU_ALLERGENS: list[str] = [
    "celery",
    "corn",
    "egg",
    "fish",
    "gluten",
    "milk",
    "mustard",
    "oats",
    "peanuts",
    "sesame",
    "shellfish",
    "soy",
    "tree nuts",
]

# Valid internal diet classification labels inferred from menu descriptions
DIET_LABELS: list[str] = ["veg", "non_veg", "egg", "unclear"]
