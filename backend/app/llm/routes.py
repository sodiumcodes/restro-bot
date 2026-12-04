from app.llm.nodes.dish_info_node import needs_data_answer
from app.llm.state import AgentState

def route_after_user_input(state: AgentState) -> str:
    """Route conversation after customer input analysis."""
    # Only a cart request may change the cart. "Add something cheaper" has to search first.
    if state.get("intent") == "cart_action" and (state.get("cart_actions") or not state.get("wants_cheaper")):
        return "cart"

    # Dish and cafe facts come from stored data, not from the reply model.
    if needs_data_answer(state):
        return "dish_info"

    # Never run retrieval when has_allergies has no specific allergens yet.
    if state.get("allergy_status") == "has_allergies" and not (state.get("allergens") or []):
        return "ask_allergens"

    # "Something cheaper" needs a new search however the message was classified.
    if state.get("wants_cheaper"):
        return "retrieve"

    intent = state.get("intent", "unclear")

    # Greetings and general questions respond directly without menu retrieval.
    if intent in (
        "greeting",
        "general_question",
        "preference_only",
    ):
        return "respond"

    # Menu-related requests route directly to retrieval (never block recommendations).
    if intent in ("recommendation", "menu_question"):
        return "retrieve"

    # Only truly unclear/ambiguous requests need clarification.
    return "clarify"
