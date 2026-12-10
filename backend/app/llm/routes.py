from app.llm.state import AgentState


def route_after_user_input(state: AgentState) -> str:
    """Route conversation after customer input analysis."""
    intent = state.get("intent", "unclear")

    # Greetings, general questions and preference updates need no menu retrieval.
    if intent in ("greeting", "general_question", "preference_only", "cart_action"):
        return "respond"

    if intent in ("recommendation", "menu_question"):
        return "retrieve"

    # Only truly unclear input needs clarification.
    return "clarify"
