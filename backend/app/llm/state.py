from typing import Annotated, Literal, TypedDict
from langgraph.graph.message import add_messages
from app.core.dietary import DietaryPreference

Intent = Literal[
    "greeting",
    "recommendation",
    "menu_question",
    "general_question",
    "preference_only",
    "cart_action",
    "unclear",
]


class AgentState(TypedDict, total=False):
    # Conversation history
    messages: Annotated[list, add_messages]

    # Cafe context for scoping and prompt personalization
    cafe_id: str
    cafe_name: str
    cafe_tagline: str | None
    cafe_cuisine: str | None

    # Per-turn input
    user_query: str
    selected_options: dict | None  # answers from option buttons, applied before the LLM reads the text
    cart_lines: list[dict]  # name + allergens of current cart lines, for the allergy follow-up

    intent: Intent

    # Preferences are optional. Defaults: no diet preference, no allergens, nothing asked yet.
    dietary_preference: DietaryPreference
    allergens: list[str]  # canonical names; empty means none declared
    dietary_asked: bool
    allergens_asked: bool

    # Per-turn output
    retrieved_items: list[dict]
    response: str
    options: dict | None
