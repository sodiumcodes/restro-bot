"""LLM-based diet classification for menu ingestion."""
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel
from app.core.dietary import DIET_LABELS, DietLabel

DIET_SYSTEM_PROMPT = (
    "You classify cafe menu items into veg, non_veg, egg, or unclear using ONLY the item's "
    "name, description, and allergens text. Never guess. Use 'unclear' if the description does "
    "not clearly indicate diet. Provide a short reason quoting the relevant phrase."
)


class DietItemClassification(BaseModel):
    index: int
    diet_label: DietLabel
    reason: str


class DietBatchResponse(BaseModel):
    results: list[DietItemClassification]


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
                if 0 <= entry.index < len(batch) and entry.diet_label in DIET_LABELS:
                    results[start + entry.index] = (entry.diet_label, entry.reason.strip() or "Inferred from description")
        except Exception:
            # Fail safe: leave batch items as 'unclear' rather than guessing.
            continue
    return results
