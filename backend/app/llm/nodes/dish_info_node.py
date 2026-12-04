"""Answers price and allergen questions about named dishes straight from menu data."""
import re
from decimal import Decimal
from typing import Any

from langchain_core.messages import AIMessage

from app.llm.retrieval import has_allergen_conflict, normalize_allergens
from app.llm.state import AgentState

# A short name such as "pizza" can match many dishes; keep the answer readable.
MAX_DISHES = 4


def _word_pattern(phrase: str) -> str:
    # Singular and plural forms both match.
    stem = phrase[:-1] if phrase.endswith("s") and len(phrase) > 3 else phrase
    return r"(?<!\w)" + re.escape(stem) + r"(?:e?s)?(?!\w)"


def find_asked_dishes(asked: list[str], query: str, menu: list[dict]) -> list[dict]:
    """Match the dishes a customer asked about against this cafe's menu."""
    found: dict[str, dict] = {}
    for phrase in (p.strip().casefold() for p in asked if p.strip()):
        matches = [i for i in menu if i["name"].casefold() == phrase]
        if not matches:
            matches = [i for i in menu if re.search(_word_pattern(phrase), i["name"], re.IGNORECASE)]
            matches = [i for i in matches if i["is_available"]] or matches
        found.update({i["name"]: i for i in matches})

    # Full names written in the question are matched even if the model did not extract them.
    remaining = query
    for item in sorted(menu, key=lambda i: len(i["name"]), reverse=True):
        remaining, count = re.subn(_word_pattern(item["name"].casefold()), " ", remaining, flags=re.IGNORECASE)
        if count:
            found.setdefault(item["name"], item)
    return list(found.values())


def _format_price(price: str) -> str:
    amount = Decimal(str(price))
    return f"₹{int(amount)}" if amount == amount.to_integral_value() else f"₹{amount:.2f}"


def _allergen_answer(item: dict, concerns: list[str]) -> str:
    listed = [a.strip() for a in item.get("allergens") or [] if a.strip()]
    # Blank means "not specified", never "free of allergens".
    if not listed:
        return f"The menu doesn't specify allergens for {item['name']}, so please confirm with our staff."

    answer = f"{item['name']} lists these allergens: {', '.join(listed)}."
    matched = [c for c in concerns if has_allergen_conflict(listed, "", normalize_allergens([c]))]
    others = [c for c in concerns if c not in matched]
    if matched:
        answer += f" That includes {', '.join(matched)}, which you asked about or mentioned."
    # Absence from the list proves nothing, so only staff can answer for these.
    if others:
        answer += f" For {', '.join(others)}, please confirm with our staff."
    return answer


def answer_dish_question(state: AgentState) -> dict[str, Any]:
    menu = state.get("cafe_menu", []) or []
    dishes = find_asked_dishes(state.get("asked_dishes") or [], state.get("user_query", ""), menu)
    available = [d for d in dishes if d["is_available"]]

    if not dishes:
        response = "I couldn't find that dish on our menu. Could you give me its name as the menu has it, or ask our staff?"
    elif not available:
        response = f"Sorry, {dishes[0]['name']} is currently unavailable."
    else:
        concerns = list(dict.fromkeys(
            a.strip().casefold()
            for a in [*(state.get("asked_allergens") or []), *(state.get("allergens") or [])]
            if a.strip() and a.strip().casefold() != "none"
        ))
        parts = []
        for dish in available[:MAX_DISHES]:
            if state.get("asks_price"):
                parts.append(f"{dish['name']} is {_format_price(dish['price'])}.")
            if state.get("asks_allergens"):
                parts.append(_allergen_answer(dish, concerns))
        if len(available) > MAX_DISHES:
            parts.append("There are more matches, so tell me which one you mean.")
        # Unavailable dishes are not shown when there is something else to answer.
        if len(available) < len(dishes):
            parts.append("One of the dishes you asked about isn't available today.")
        response = " ".join(parts)

    return {"response": response, "messages": [AIMessage(content=response)]}


def is_dish_question(state: AgentState) -> bool:
    """True for a price or allergen question that points at particular dishes."""
    if not (state.get("asks_price") or state.get("asks_allergens")):
        return False
    return bool(state.get("asked_dishes")) or bool(
        find_asked_dishes([], state.get("user_query", ""), state.get("cafe_menu", []) or [])
    )
