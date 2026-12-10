import json
from typing import Any, Callable
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from app.core.dietary import (
    ALLERGY_QUESTION_OPTIONS,
    DIETARY_QUESTION_OPTIONS,
    avoid_set,
    canonical_allergens,
    normalize_dietary_preference,
)
from app.llm.models import UserInputAnalysis
from app.llm.state import AgentState
from app.llm.prompts import USER_INPUT_PROMPT, build_response_system_prompt

NO_ALLERGY_ANSWERS = {"none", "no", "no allergies"}


def _option_group(key: str, group_type: str, pairs: list[tuple[str, str]]) -> dict:
    return {
        "key": key,
        "type": group_type,
        "options": [{"label": label, "value": value} for label, value in pairs],
    }


def apply_preferences(state: AgentState, dietary: Any = None, allergens: Any = None) -> dict[str, Any]:
    """Merge newly stated preferences into state. None means "not mentioned", so earlier answers are kept."""
    updates: dict[str, Any] = {}

    preference = normalize_dietary_preference(dietary)
    if preference:
        updates["dietary_preference"] = preference
        updates["dietary_asked"] = True

    if allergens is not None:
        values = [allergens] if isinstance(allergens, str) else list(allergens)
        named = canonical_allergens(v for v in values if str(v).strip().casefold() not in NO_ALLERGY_ANSWERS)
        # An explicit "none" clears earlier allergens; named ones add to them.
        updates["allergens"] = sorted(set(state.get("allergens", [])) | named) if named else []
        updates["allergens_asked"] = True

    return updates


# --------------------------------------------------
# User input understanding node
# --------------------------------------------------

def build_user_input_node(llm):

    structured_llm = llm.with_structured_output(UserInputAnalysis)

    def process_user_input(state: AgentState) -> dict[str, Any]:
        # Per-turn outputs start empty so earlier suggestions or option buttons are not re-sent.
        updates: dict[str, Any] = {"retrieved_items": [], "options": None}

        # Button answers are explicit, so apply them before reading the free text.
        chosen = state.get("selected_options") or {}
        updates.update(apply_preferences(state, chosen.get("dietary"), chosen.get("allergens")))

        user_query = state.get("user_query", "").strip()
        if not user_query:
            updates["intent"] = "unclear"
            return updates

        result = structured_llm.invoke([
            SystemMessage(content=USER_INPUT_PROMPT),
            HumanMessage(content=user_query),
        ])
        updates.update(apply_preferences({**state, **updates}, result.dietary_preference, result.allergens))
        updates["intent"] = result.intent
        return updates

    return process_user_input


# --------------------------------------------------
# Clarification node
# --------------------------------------------------

def ask_clarification(state: AgentState) -> dict[str, Any]:
    # General clarification that never forces dietary or allergy questions.
    return {"response": "I'm here to help! What can I get for you today, or would you like to hear about our favorites?"}


# --------------------------------------------------
# Menu retrieval node
# --------------------------------------------------

def build_retrieval_node(retrieval_fn: Callable[..., list[dict]]):

    def retrieve_menu(state: AgentState) -> dict[str, Any]:
        items = retrieval_fn(
            dietary_preference=state.get("dietary_preference", "no_preference"),
            allergens=state.get("allergens", []),
            query=state.get("user_query", ""),
            cafe_id=state.get("cafe_id", ""),
        )
        return {"retrieved_items": items}

    return retrieve_menu


# --------------------------------------------------
# Response generation node
# --------------------------------------------------

def build_response_generation_node(llm):

    def generate_response(state: AgentState) -> dict[str, Any]:

        intent = state.get("intent", "unclear")
        dietary_asked = state.get("dietary_asked", False)
        options = None

        # Cart functionality is not connected yet.
        if intent == "cart_action":
            return {
                "response": "I can help with cart operations once that functionality is available. I haven't made any changes to your cart.",
                "options": None,
            }

        retrieved = state.get("retrieved_items", []) or []
        menu_context = json.dumps(retrieved, ensure_ascii=False, default=str)
        user_query = state.get("user_query", "")
        dietary_preference = state.get("dietary_preference", "no_preference")
        allergens = state.get("allergens", [])

        # Ask about diet only when candidates really differ, and never twice.
        candidate_diets = {
            item.get("diet_label")
            for item in retrieved
            if item.get("diet_label") in ("veg", "non_veg", "egg")
        }
        ask_dietary = dietary_preference == "no_preference" and not dietary_asked and len(candidate_diets) > 1

        jit_instruction = ""
        if ask_dietary:
            dietary_asked = True
            jit_instruction = (
                "\n\nInstruction: Candidate dishes exist in multiple dietary variants (both veg and non-veg). "
                "Warmly ask whether they prefer veg, non-veg, or egg."
            )
            options = _option_group("dietary", "single_select", DIETARY_QUESTION_OPTIONS)

        system_prompt = build_response_system_prompt(
            cafe_name=state.get("cafe_name") or "our cafe",
            cafe_tagline=state.get("cafe_tagline"),
            cafe_cuisine=state.get("cafe_cuisine"),
        )

        response = llm.invoke([
            SystemMessage(content=system_prompt),
            HumanMessage(
                content=(
                    f"Customer query:\n{user_query}\n\n"
                    f"Customer intent: {intent}\n\n"
                    f"Retrieved menu items:\n{menu_context}\n\n"
                    f"Dietary preference: {dietary_preference}\n"
                    f"Declared allergens: {', '.join(allergens) if allergens else 'none declared'}"
                    f"{jit_instruction}"
                )
            ),
        ])

        response_text = response.content
        if not isinstance(response_text, str):
            response_text = str(response_text)

        return {
            "response": response_text,
            "dietary_asked": dietary_asked,
            "options": options,
        }

    return generate_response


# --------------------------------------------------
# Follow-up node: allergy question and cart allergen warning
# --------------------------------------------------

def add_follow_ups(state: AgentState) -> dict[str, Any]:
    text = state.get("response", "")
    options = state.get("options")
    cart_lines = state.get("cart_lines") or []
    updates: dict[str, Any] = {}

    # Ask about allergies once, after the first item lands in the cart, unless another question is pending.
    if options is None and cart_lines and not state.get("allergens_asked", False):
        options = _option_group("allergens", "multi_select", ALLERGY_QUESTION_OPTIONS)
        updates["allergens_asked"] = True

    avoid = avoid_set(state.get("allergens"))
    conflicts = []
    for line in cart_lines:
        overlap = canonical_allergens(line.get("allergens")) & avoid
        if overlap:
            conflicts.append(f"{line['name']} ({', '.join(sorted(overlap))})")
    if conflicts:
        text += f"\n\n⚠️ Note: Item in your cart contains an ingredient you reported: {'; '.join(conflicts)}."

    return {
        **updates,
        "response": text,
        "messages": [AIMessage(content=text)],
        "options": options,
    }
