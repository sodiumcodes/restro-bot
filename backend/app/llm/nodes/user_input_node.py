import json
import logging
from typing import Any, Callable
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from app.core.constants import (
    DEFAULT_DIETARY_PREFERENCE,
    DEFAULT_ALLERGY_STATUS,
    DEFAULT_ALLERGENS,
    DEFAULT_ALLERGENS_CONFIRMED,
    DEFAULT_DIETARY_ASKED,
    DEFAULT_ALLERGENS_ASKED,
)
from app.core.guardrails import build_fallback_reply, find_reply_problem, validate_output
from app.llm.models import ChatReply, UserInputAnalysis
from app.llm.nodes.memory import price_ceiling, recent_history, suggestions_note
from app.llm.state import AgentState
from app.llm.prompts import USER_INPUT_PROMPT, build_response_system_prompt

logger = logging.getLogger(__name__)

# The first answer plus one retry.
REPLY_ATTEMPTS = 2


def _checked_reply(reply_llm, messages: list, state: AgentState) -> str | None:
    """Return a reply that passes validation, or None if no attempt did."""
    retrieved = state.get("retrieved_items", []) or []
    cafe_menu = state.get("cafe_menu", []) or []

    for _ in range(REPLY_ATTEMPTS):
        try:
            result = reply_llm.invoke(messages)
        except ValueError as exc:
            # Unreadable output counts as a failed attempt. Outages are left to raise.
            problem = f"The output could not be read ({type(exc).__name__})."
        else:
            problem = find_reply_problem(
                result.reply,
                result.mentioned_dishes,
                retrieved,
                cafe_menu,
                state.get("user_query", ""),
                cafe_name=state.get("cafe_name") or "",
            )
            if problem is None:
                # Swaps in the standard message if the dish asked about is unavailable.
                return validate_output(result.reply, cafe_menu)

        logger.warning("Rejected a generated reply: %s", problem)
        messages = [*messages, HumanMessage(content=f"Your previous reply was rejected: {problem} Write it again.")]
    return None


# --------------------------------------------------
# User input understanding node
# --------------------------------------------------

def build_user_input_node(llm):

    structured_llm = llm.with_structured_output(UserInputAnalysis)

    def process_user_input(state: AgentState) -> dict[str, Any]:

        user_query = state.get("user_query", "").strip()
        if not user_query:
            return {}

        # Interpret the latest message, with earlier ones to resolve what it refers to.
        history = recent_history(state)
        latest = HumanMessage(content=user_query)
        result = structured_llm.invoke(
            [SystemMessage(content=USER_INPUT_PROMPT + suggestions_note(state)), *history, latest]
        )
        # An old message must not set a preference, so any found is re-read from the latest one alone.
        preferences = result
        if history and (result.dietary_preference or result.allergy_status in ("has_allergies", "none")):
            preferences = structured_llm.invoke([SystemMessage(content=USER_INPUT_PROMPT), latest])
        # Preserve existing dietary preference unless updated by customer
        dietary_asked = state.get("dietary_asked", DEFAULT_DIETARY_ASKED)
        if preferences.dietary_preference is not None:
            dietary = preferences.dietary_preference
            dietary_asked = True
        else:
            dietary = state.get("dietary_preference", DEFAULT_DIETARY_PREFERENCE)
        # Preserve existing allergy information unless explicitly updated
        allergy_status = state.get("allergy_status", DEFAULT_ALLERGY_STATUS)
        allergens = state.get("allergens", DEFAULT_ALLERGENS)
        allergens_confirmed = state.get("allergens_confirmed", DEFAULT_ALLERGENS_CONFIRMED)
        allergens_asked = state.get("allergens_asked", DEFAULT_ALLERGENS_ASKED)

        if not state.get("allergens_overridden"):
            if preferences.allergy_status == "none":
                allergy_status = "none"
                allergens = []
                allergens_confirmed = True
                allergens_asked = True

            elif preferences.allergy_status == "has_allergies":
                allergy_status = "has_allergies"
                if preferences.allergens is not None:
                    allergens = list(
                        dict.fromkeys(allergens + preferences.allergens)
                    )
                if allergens:
                    allergens_confirmed = True
                    allergens_asked = True
                else:
                    # Defer confirmation until the customer names specific allergens.
                    allergens_confirmed = False

        # Sensible defaults mean recommendations are never blocked
        return {
            "intent": result.intent,
            "asks_price": result.asks_price and not result.wants_cheaper,
            "asks_allergens": result.asks_allergens and not result.wants_cheaper,
            "asks_details": result.asks_details and not result.wants_cheaper,
            "wants_cheaper": result.wants_cheaper,
            # Without history the customer's own words are already complete.
            "search_query": result.search_query.strip() if history else "",
            "cafe_topics": result.cafe_topics,
            "asked_dishes": result.asked_dishes,
            "asked_allergens": result.asked_allergens,
            "dietary_preference": dietary,
            "allergy_status": allergy_status,
            "allergens": allergens,
            "allergens_confirmed": allergens_confirmed,
            "dietary_asked": dietary_asked,
            "allergens_asked": allergens_asked,
            "preferences_complete": True,
        }

    return process_user_input


# --------------------------------------------------
# Clarification node
# --------------------------------------------------

def ask_clarification(state: AgentState) -> dict[str, Any]:
    # General clarification node that never forces dietary or allergy questions
    response = "I'm here to help! What can I get for you today, or would you like to hear about our favorites?"

    return {
        "response": response,
        "messages": [AIMessage(content=response)],
    }


def ask_allergens(state: AgentState) -> dict[str, Any]:
    """Ask which specific allergens the customer has when none were named."""
    response = (
        "Of course — I want to keep your order safe. "
        "Which specific allergens should I avoid for you (for example: milk/dairy, gluten, peanuts, tree nuts, egg, soy)?"
    )
    return {
        "response": response,
        "messages": [AIMessage(content=response)],
    }

# --------------------------------------------------
# Menu retrieval node
# --------------------------------------------------

def build_retrieval_node(
    retrieval_fn: Callable[
        ...,
        list[dict],
    ],
):

    def retrieve_menu(state: AgentState) -> dict[str, Any]:
        # Default safely to no-preference so customer requests (like "pizza") are never blocked
        dietary = state.get("dietary_preference", DEFAULT_DIETARY_PREFERENCE)
        allergy_status = state.get("allergy_status", DEFAULT_ALLERGY_STATUS)
        allergens = state.get("allergens", DEFAULT_ALLERGENS)
        cafe_id = state.get("cafe_id", "")

        # Map "unknown" allergy status to "none" for retrieval filtering so no exclusion filter is applied
        effective_allergy_status = "none" if allergy_status == "unknown" else allergy_status

        ceiling = price_ceiling(state) if state.get("wants_cheaper") else None
        limits = {} if ceiling is None else {"max_price": ceiling}

        items = retrieval_fn(
            dietary,
            effective_allergy_status,
            allergens,
            state.get("search_query") or state.get("user_query", ""),
            cafe_id=cafe_id,
            **limits,
        )

        found = {"retrieved_items": items, "price_limited": ceiling is not None}
        # A search with no results keeps the earlier list to refer back to.
        if items:
            found["last_suggested"] = [{"id": i.get("id"), "name": i["name"]} for i in items]
        return found

    return retrieve_menu


# --------------------------------------------------
# Response generation node
# --------------------------------------------------

def build_response_generation_node(llm):

    reply_llm = llm.with_structured_output(ChatReply)

    def generate_response(state: AgentState) -> dict[str, Any]:

        intent = state.get("intent", "unclear")
        dietary_asked = state.get("dietary_asked", False)
        options = None
        cheaper_search = state.get("wants_cheaper") and state.get("price_limited")

        # Cart functionality is not connected yet.
        if intent == "cart_action":
            response_text = (
                "I can help with cart operations once that functionality is available. I haven't made any changes to your cart."
            )

        elif cheaper_search and not state.get("retrieved_items"):
            response_text = (
                "I couldn't find anything cheaper than that to suit you. "
                "Want to try a different kind of dish?"
            )

        else:
            retrieved = state.get("retrieved_items", []) or []
            menu_context = json.dumps(
                retrieved,
                ensure_ascii=False,
                default=str,
            )

            user_query = state.get("user_query", "")

            # Dietary JIT: only ask if cafe-scoped candidates have >1 confirmed diet_label.
            candidate_diets = {
                item.get("diet_label")
                for item in retrieved
                if item.get("diet_label") in ("veg", "non_veg", "egg")
            }

            ask_dietary = (
                state.get("dietary_preference", "no-preference") == "no-preference"
                and not dietary_asked
                and len(candidate_diets) > 1
            )

            price_note = (
                "\n\nThe system has checked that these items cost less than what the customer was comparing with."
                if cheaper_search else ""
            )

            jit_instruction = ""
            if ask_dietary:
                dietary_asked = True
                jit_instruction = (
                    "\n\nInstruction: Candidate dishes exist in multiple dietary variants (both veg and non-veg). "
                    "Warmly ask whether they prefer veg, non-veg, or egg."
                )
                options = {
                    "key": "dietary",
                    "type": "single_select",
                    "options": [
                        {"label": "Vegetarian", "value": "veg"},
                        {"label": "Non-Vegetarian", "value": "non-veg"},
                        {"label": "Egg", "value": "egg"},
                        {"label": "No Preference", "value": "no-preference"},
                    ],
                }

            system_prompt = build_response_system_prompt(
                cafe_name=state.get("cafe_name") or "our cafe",
                cafe_tagline=state.get("cafe_tagline"),
                cafe_cuisine=state.get("cafe_cuisine"),
            )

            messages = [
                SystemMessage(content=system_prompt),
                *recent_history(state),
                HumanMessage(
                    content=(
                        f"Customer query:\n{user_query}\n\n"
                        f"Customer intent: {intent}\n\n"
                        f"Retrieved menu items:\n{menu_context}\n\n"
                        f"Dietary preference: "
                        f"{state.get('dietary_preference')}\n"
                        f"Allergy status: "
                        f"{state.get('allergy_status')}\n"
                        f"Allergens: "
                        f"{state.get('allergens', [])}"
                        f"{price_note}"
                        f"{jit_instruction}"
                    )
                ),
            ]

            response_text = _checked_reply(reply_llm, messages, state) or build_fallback_reply(
                intent=intent,
                retrieved_items=retrieved,
                cafe_menu=state.get("cafe_menu", []) or [],
                cafe_name=state.get("cafe_name") or "our cafe",
                has_allergies=state.get("allergy_status") == "has_allergies",
                ask_dietary=ask_dietary,
            )

        result_payload = {
            "response": response_text,
            "messages": [AIMessage(content=response_text)],
            "dietary_asked": dietary_asked,
        }
        if options is not None:
            result_payload["options"] = options

        return result_payload

    return generate_response
