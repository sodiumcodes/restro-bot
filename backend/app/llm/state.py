from typing import Annotated, Literal, TypedDict
from langgraph.graph.message import add_messages

DietaryPreference = Literal[
    "veg",
    "non-veg",
    "egg",
    "no-preference",
]
AllergyStatus = Literal[
    "has_allergies",
    "none",
    "unknown",
]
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

    # Cafe context for multi-cafe scoping and prompt personalization
    cafe_id: str
    cafe_name: str
    cafe_tagline: str | None
    cafe_cuisine: str | None

    # Latest user input
    user_query: str

    # Customer intent
    intent: Intent
    
    # User preferences initialized with sensible defaults
    dietary_preference: DietaryPreference
    allergy_status: AllergyStatus
    allergens: list[str]
    allergens_confirmed: bool
    # True on turns where selected_options.allergens explicitly overrides LLM extraction
    allergens_overridden: bool

    # Just-in-time question flags
    dietary_asked: bool
    allergens_asked: bool

    # Workflow information
    preferences_complete: bool

    # Name, availability, price and allergens of every dish of the cafe
    cafe_menu: list[dict]

    # What the latest message asks about particular dishes
    asks_price: bool
    asks_allergens: bool
    asks_details: bool
    cafe_topics: list[str]
    # The cafe's stored details, such as opening hours and Wi-Fi
    cafe_info: dict
    asked_dishes: list[str]
    asked_allergens: list[str]

    # Follow-ups: the complete search request, and whether it asks for a lower price
    search_query: str
    wants_cheaper: bool
    # True when the latest search was limited to cheaper dishes
    price_limited: bool

    # Cart changes the latest message asks for
    cart_actions: list[dict]

    # Retrieval results
    retrieved_items: list[dict]
    # Id and name of the dishes last shown, in the order shown
    last_suggested: list[dict]

    # Final chatbot response
    response: str

    # Selectable options attached to response
    options: dict | None
