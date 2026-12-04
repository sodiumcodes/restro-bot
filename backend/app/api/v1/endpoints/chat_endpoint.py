"""
Chat API endpoints for Cafe Chatbot.
Responsibilities:
    - Validate customer sessions.
    - Validate ordering-session status.
    - Persist incoming customer messages.
    - Execute the LangGraph workflow.
    - Persist assistant responses.
"""

import logging
from uuid import UUID
from fastapi import Depends, HTTPException, Request
from langchain_core.messages import HumanMessage
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.api.v1.router import chat_router as router
from app.core.constants import (
    DEFAULT_DIETARY_PREFERENCE,
    DEFAULT_ALLERGY_STATUS,
    DEFAULT_ALLERGENS,
    DEFAULT_ALLERGENS_CONFIRMED,
    DEFAULT_DIETARY_ASKED,
    DEFAULT_ALLERGENS_ASKED,
)
from app.core.guardrails import validate_input, validate_output
from app.core.rate_limit import chat_ip_limiter, chat_limiter
from app.database.connection import get_db
from app.database.models.cafe import Cafe
from app.database.models.order import Order
from app.schemas.chat_schema import (
    ChatRequest,
    ChatResponse,
    ChatSuggestion,
    SelectableOptionGroup,
    SelectableOptionItem,
)
from app.services import cart_service
from app.services.chat_service import get_chat_history, save_chat_message, to_langchain_messages
from app.services.menu_service import get_cafe_menu_summary
from app.llm.retrieval import has_allergen_conflict, normalize_allergens
from app.services.session_service import (
    get_chat_session,
    validate_session_active,
    update_session_activity,
    load_preferences,
    save_preferences,
    SessionNotFoundError,
    SessionExpiredError,
    SessionCompletedError,
    SessionClosedError,
)

logger = logging.getLogger(__name__)


async def _save_preferences_after_failure(graph, config: dict, db: Session, session_id: UUID) -> None:
    """Keep what the customer just told us even though the turn failed."""
    try:
        state = await graph.aget_state(config)
        save_preferences(db, session_id, state.values)
    except Exception:
        # The original failure is the one to report.
        logger.exception("Could not save preferences for session %s", session_id)

@router.post(
    "",
    response_model=ChatResponse,
)
async def chat(
    payload: ChatRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> ChatResponse:
    """
    Process a customer message through the LangGraph workflow.
    The customer's message is persisted before graph execution.
    The assistant's response is persisted only after successful
    generation.
    """
    
    session_id: UUID = payload.session_id
    # Apply rate limiting per session and a higher cap per client IP
    chat_limiter.check(request, key=f"session:{session_id}")
    chat_ip_limiter.check(request)

    # Validate input guardrails before database persistence or graph execution
    is_valid, refusal_or_error = validate_input(payload.message)
    if not is_valid:
        if "exceeds" in refusal_or_error or "empty" in refusal_or_error:
            raise HTTPException(status_code=400, detail=refusal_or_error)
        return ChatResponse(session_id=session_id, response=refusal_or_error)

    # Step 1: Validate the customer session and check idle expiry / completion status.
    try:
        chat_session = validate_session_active(db=db, session_id=session_id, slide_activity=True)
    except SessionNotFoundError:
        raise HTTPException(
            status_code=404,
            detail="Chat session not found.",
        )
    except SessionExpiredError as e:
        raise HTTPException(
            status_code=410,
            detail=str(e),
        )
    except (SessionCompletedError, SessionClosedError) as e:
        raise HTTPException(
            status_code=409,
            detail=str(e),
        )

    # Step 2: Persist the customer's message.
    save_chat_message(
        db=db,
        session_id=session_id,
        role="user",
        content=payload.message,
    )

    # Step 4: Update session activity.
    update_session_activity(
        db=db,
        session_id=session_id,
    )

    # Step 5: Retrieve the compiled LangGraph workflow.
    graph = request.app.state.graph

    # Every customer session maps to one LangGraph thread.
    config = {
        "configurable": {
            "thread_id": str(session_id),
        }
    }

    # Step 6: Check whether LangGraph already has a checkpoint.
    # If it does, only the latest message should be supplied.
    # Otherwise, restore the persisted conversation messages.
    try:
        graph_state = await graph.aget_state(config)

        if graph_state.values:
            graph_messages = [
                HumanMessage(content=payload.message)
            ]
        else:
            history = get_chat_history(
                db=db,
                session_id=session_id,
                limit=None,
            )

            graph_messages = to_langchain_messages(history)

        # Step 7: Prepare the graph input with cafe context and initial defaults if new thread
        cafe = db.get(Cafe, chat_session.cafe_id) if getattr(chat_session, "cafe_id", None) else None
        graph_input = {
            "user_query": payload.message,
            "messages": graph_messages,
            "cafe_id": getattr(chat_session, "cafe_id", ""),
            "cafe_name": cafe.name if cafe else "our cafe",
            "cafe_tagline": cafe.tagline if cafe else None,
            "cafe_cuisine": cafe.cuisine if cafe else None,
            # The session cafe's menu: replies are checked, and dish questions answered, from it.
            "cafe_menu": [
                {
                    "name": item["name"],
                    "is_available": item["is_available"],
                    "price": str(item.get("price", "")),
                    "allergens": item.get("allergens"),
                }
                for item in (
                    get_cafe_menu_summary(db=db, cafe_id=chat_session.cafe_id)
                    if getattr(chat_session, "cafe_id", None)
                    else []
                )
            ],
            # Clear per-turn suggestions and option chips so old ones don't repeat on later turns.
            "retrieved_items": [],
            "options": None,
        }
        if not graph_state.values:
            graph_input.update({
                "dietary_preference": DEFAULT_DIETARY_PREFERENCE,
                "allergy_status": DEFAULT_ALLERGY_STATUS,
                "allergens": list(DEFAULT_ALLERGENS),
                "allergens_confirmed": DEFAULT_ALLERGENS_CONFIRMED,
                "dietary_asked": DEFAULT_DIETARY_ASKED,
                "allergens_asked": DEFAULT_ALLERGENS_ASKED,
                "preferences_complete": True,
            })

        # The database wins over in-memory state, which a restart or another worker can leave behind.
        graph_input.update(load_preferences(chat_session))

        # Reset per-turn override flag unless selected_options.allergens is explicitly sent.
        graph_input["allergens_overridden"] = False

        # If customer submitted structured options from buttons/chips, update state directly
        if payload.selected_options:
            if payload.selected_options.dietary is not None:
                graph_input["dietary_preference"] = payload.selected_options.dietary
                graph_input["dietary_asked"] = True
            if payload.selected_options.allergens is not None:
                chosen_allergens = payload.selected_options.allergens
                if not chosen_allergens or [a.lower() for a in chosen_allergens] == ["none"]:
                    graph_input["allergy_status"] = "none"
                    graph_input["allergens"] = []
                else:
                    graph_input["allergy_status"] = "has_allergies"
                    graph_input["allergens"] = chosen_allergens
                graph_input["allergens_confirmed"] = True
                graph_input["allergens_asked"] = True
                graph_input["allergens_overridden"] = True

        # Step 8: Execute the asynchronous LangGraph workflow.
        try:
            result = await graph.ainvoke(
                graph_input,
                config=config,
            )
        except Exception:
            await _save_preferences_after_failure(graph, config, db, session_id)
            raise

        # A failure here fails the turn: silently forgetting an allergy is not acceptable.
        save_preferences(db, session_id, result)

        response_text = result.get("response")

        if not isinstance(response_text, str) or not response_text.strip():
            raise RuntimeError(
                "LangGraph did not return a valid response."
            )

        # Apply output guardrails with the session cafe's menu before persistence and return
        cafe_menu = (
            get_cafe_menu_summary(db=db, cafe_id=chat_session.cafe_id)
            if getattr(chat_session, "cafe_id", None)
            else []
        )
        response_text = validate_output(response_text, available_menu_items=cafe_menu)

        # Retrieve current cart snapshot before saving so allergen warnings are persisted in history.
        current_cart = None
        try:
            current_cart = cart_service.get_cart(db, session_id)
        except Exception:
            logger.warning("Could not attach cart snapshot for session %s", session_id)

        cart_lines = current_cart.lines if current_cart else []
        user_allergens = [a for a in (result.get("allergens") or []) if str(a).strip()]
        if user_allergens and cart_lines:
            user_tokens = normalize_allergens(user_allergens)
            conflicts = []
            unspecified = []
            for line in cart_lines:
                if has_allergen_conflict(line.allergens, "", user_tokens):
                    listed = ", ".join(line.allergens) if line.allergens else "listed allergen"
                    conflicts.append(f"{line.name} ({listed})")
                elif not line.allergens:
                    # Blank allergens means not specified, never allergen-free.
                    unspecified.append(line.name)
            if conflicts:
                warning_msg = f"\n\n⚠️ Note: Item in your cart contains an ingredient you reported: {'; '.join(conflicts)}."
                if warning_msg.strip() not in response_text:
                    response_text += warning_msg
            if unspecified:
                unspec_msg = (
                    f"\n\n⚠️ Note: Allergens are not specified for {', '.join(unspecified)} — "
                    "please confirm with our staff."
                )
                if unspec_msg.strip() not in response_text:
                    response_text += unspec_msg

        # Step 9: Persist the assistant's response (including any allergen warnings).
        save_chat_message(
            db=db,
            session_id=session_id,
            role="assistant",
            content=response_text,
        )

        # Step 10: Extract suggested items and current cart snapshot for the frontend.
        raw_items = result.get("retrieved_items", []) or []
        suggestions = [
            ChatSuggestion(
                item_id=item["id"],
                name=item["name"],
                price=item["price"],
                diet_label=item.get("diet_label"),
                allergens=item.get("allergens"),
                image_url=item.get("image_url"),
                description=item.get("description"),
            )
            for item in raw_items
            if "id" in item and "name" in item
        ]

        # Retrieve structured options emitted by graph nodes (e.g. JIT dietary question)
        selectable_options = None
        options_dict = result.get("options")
        if options_dict and isinstance(options_dict, dict):
            selectable_options = SelectableOptionGroup(
                key=options_dict["key"],
                type=options_dict["type"],
                options=[
                    SelectableOptionItem(label=o["label"], value=o["value"])
                    for o in options_dict.get("options", [])
                ],
            )

        # JIT Allergy Question: if first item is in cart, allergens_confirmed is False,
        # allergens_asked is False, and no question was asked this turn:
        if (
            cart_lines
            and not result.get("allergens_confirmed", False)
            and not result.get("allergens_asked", False)
            and selectable_options is None
        ):
            await graph.aupdate_state(config, {"allergens_asked": True})
            save_preferences(db, session_id, {**result, "allergens_asked": True})
            selectable_options = SelectableOptionGroup(
                key="allergens",
                type="multi_select",
                options=[
                    SelectableOptionItem(label="Dairy / Milk", value="milk"),
                    SelectableOptionItem(label="Gluten", value="gluten"),
                    SelectableOptionItem(label="Peanuts", value="peanuts"),
                    SelectableOptionItem(label="Tree Nuts", value="tree nuts"),
                    SelectableOptionItem(label="Egg", value="egg"),
                    SelectableOptionItem(label="Soy", value="soy"),
                    SelectableOptionItem(label="None", value="none"),
                ],
            )

        # Step 11: Return enriched chat response.
        return ChatResponse(
            session_id=session_id,
            response=response_text,
            suggestions=suggestions,
            options=selectable_options,
            cart=current_cart,
        )

    except HTTPException:
        raise

    except Exception as exc:
        logger.exception(
            "Chat processing failed for session %s",
            session_id,
        )

        raise HTTPException(
            status_code=503,
            detail="Unable to process your message right now. Please try again.",
        ) from exc
