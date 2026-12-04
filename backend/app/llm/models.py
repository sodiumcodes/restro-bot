from typing import Literal
from pydantic import BaseModel, Field

CafeTopic = Literal[
    "opening_hours",
    "wifi",
    "wifi_password",
    "parking",
    "restroom",
    "charging_points",
    "seating",
    "payment_methods",
]


class ChatReply(BaseModel):
    """The bot's reply, with the dishes it names so they can be checked against the menu."""

    reply: str = Field(min_length=1, description="What to say to the customer.")
    mentioned_dishes: list[str] = Field(
        default_factory=list, description="Exact menu name of every dish named in the reply."
    )

class UserInputAnalysis(BaseModel):
    """Structured interpretation of the customer's latest message."""

    intent: Literal[
        "greeting",
        "recommendation",
        "menu_question",
        "general_question",
        "preference_only",
        "cart_action",
        "unclear",
    ]
    dietary_preference: (
        Literal["veg", "non-veg", "egg", "no-preference"] | None
    ) = None

    allergy_status: (
        Literal["has_allergies", "none", "unknown"] | None
    ) = None
    allergens: list[str] | None = Field(default=None)

    # Questions about particular dishes, answered from menu data.
    asks_price: bool = False
    asks_allergens: bool = False
    asks_details: bool = False
    asked_dishes: list[str] = Field(default_factory=list)
    asked_allergens: list[str] = Field(default_factory=list)
    # The latest message rewritten to make sense on its own, used for menu search.
    search_query: str = ""
    wants_cheaper: bool = False
    # Questions about the cafe itself, answered from its stored details.
    cafe_topics: list[CafeTopic] = Field(default_factory=list)