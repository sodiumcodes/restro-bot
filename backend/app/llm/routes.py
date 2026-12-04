from app.llm.nodes.dish_info_node import is_dish_question
from app.llm.state import AgentState

def route_after_user_input(state: AgentState) -> str:
    """Route conversation after customer input analysis."""
    # Price and allergen facts come from menu data, not from the reply model.
    if is_dish_question(state):
        return "dish_info"

    # Never run retrieval when has_allergies has no specific allergens yet.
    if state.get("allergy_status") == "has_allergies" and not (state.get("allergens") or []):
        return "ask_allergens"

    intent = state.get("intent", "unclear")

    # Greetings and general questions respond directly without menu retrieval.
    if intent in (
        "greeting",
        "general_question",
        "preference_only",
        "cart_action",
    ):
        return "respond"

    # Menu-related requests route directly to retrieval (never block recommendations).
    if intent in ("recommendation", "menu_question"):
        return "retrieve"

    # Only truly unclear/ambiguous requests need clarification.
    return "clarify"
