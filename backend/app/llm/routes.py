from app.llm.state import AgentState

def route_after_user_input(state: AgentState) -> str:
    """Route conversation after customer input analysis."""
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
