"""LLM-based diet classification and allergen keyword checks for menu ingestion."""
import re
from typing import Literal
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel

VALID_DIET_LABELS = {"veg", "non_veg", "egg", "unclear"}

# Map description keywords to canonical allergen groups for staff-review warnings.
ALLERGEN_KEYWORD_GROUPS: dict[str, str] = {
    "milk": "milk", "ghee": "milk", "curd": "milk", "yogurt": "milk",
    "butter": "milk", "cream": "milk", "paneer": "milk", "cheese": "milk",
    "cashew": "nuts", "almond": "nuts", "walnut": "nuts", "pistachio": "nuts",
    "hazelnut": "nuts", "peanut": "peanut",
    "wheat": "gluten", "semolina": "gluten", "rava": "gluten", "maida": "gluten",
    "egg": "egg", "eggs": "egg", "soy": "soy", "sesame": "sesame",
}

DIET_SYSTEM_PROMPT = (
    "You classify cafe menu items into veg, non_veg, egg, or unclear using ONLY the item's "
    "name, description, and allergens text. Never guess. Use 'unclear' if the description does "
    "not clearly indicate diet. Provide a short reason quoting the relevant phrase."
)


class DietItemClassification(BaseModel):
    index: int
    diet_label: Literal["veg", "non_veg", "egg", "unclear"]
    reason: str


class DietBatchResponse(BaseModel):
    results: list[DietItemClassification]


def find_missing_allergen_warnings(description: str, allergens: list[str] | None) -> list[str]:
    """Return allergen keywords found in description that are missing from allergens."""
    desc_lower = description.lower()
    declared = {a.strip().lower().rstrip("s") for a in (allergens or []) if a and a.strip()}
    # Treat dairy/milk and nuts/peanut conservatively when comparing declared allergens.
    if "dairy" in declared:
        declared.add("milk")
    if "nut" in declared:
        declared.update({"cashew", "almond", "walnut", "pistachio", "hazelnut", "peanut"})

    missing = []
    for kw, group in ALLERGEN_KEYWORD_GROUPS.items():
        if re.search(rf"\b{re.escape(kw)}s?\b", desc_lower):
            if kw not in declared and group not in declared:
                missing.append(kw)
    return sorted(set(missing))


def infer_diet_batch(items: list[dict], llm, batch_size: int = 10) -> list[tuple[str, str]]:
    """Classify diet_label and reason in batches; falls back to ('unclear', ...) on error."""
    results: list[tuple[str, str]] = [("unclear", "Not specified in description") for _ in items]
    if not items or llm is None:
        return results

    structured_llm = llm.with_structured_output(DietBatchResponse)
    for start in range(0, len(items), batch_size):
        batch = items[start : start + batch_size]
        lines = [
            f"[{i}] Name: {it['name']} | Description: {it['description']} | "
            f"Allergens: {', '.join(it['allergens']) if it.get('allergens') else 'not specified'}"
            for i, it in enumerate(batch)
        ]
        try:
            resp = structured_llm.invoke([
                SystemMessage(content=DIET_SYSTEM_PROMPT),
                HumanMessage(content="Classify each item:\n" + "\n".join(lines)),
            ])
            for entry in resp.results:
                if 0 <= entry.index < len(batch) and entry.diet_label in VALID_DIET_LABELS:
                    results[start + entry.index] = (entry.diet_label, entry.reason.strip() or "Inferred from description")
        except Exception:
            # Fail safe: leave batch items as 'unclear' rather than guessing.
            continue
    return results
