"""
Chat API endpoints for Cafe Chatbot.
Responsibilities:
    - Validate customer sessions.
    - Persist incoming customer messages.
    - Execute the LangGraph workflow.
    - Persist assistant responses.
Preference handling and follow-up questions live in the graph, not here.
"""

import logging
from uuid import UUID
from fastapi import Depends, HTTPException, Request
from langchain_core.messages import HumanMessage
from sqlalchemy.orm import Session
from app.api.v1.router import chat_router as router
from app.core.guardrails import validate_input, validate_output
from app.core.rate_limit import chat_limiter
from app.database.connection import get_db
from app.database.models.cafe import Cafe
from app.schemas.chat_schema import (
    ChatRequest,
    ChatResponse,
    ChatSuggestion,
    SelectableOptionGroup,
)
from app.services import cart_service
from app.services.chat_service import get_chat_history, save_chat_message, to_langchain_messages
from app.services.session_service import validate_session_active

logger = logging.getLogger(__name__)


@router.post("", response_model=ChatResponse)
async def chat(
    payload: ChatRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> ChatResponse:
    """
    Process a customer message through the LangGraph workflow.
    The customer's message is persisted before graph execution.
    The assistant's response is persisted only after successful generation.
    """
    session_id: UUID = payload.session_id
    chat_limiter.check(request)

    # Input guardrails run before anything is stored or sent to the LLM.
    check = validate_input(payload.message)
    if not check.allowed:
        if check.is_refusal:
            return ChatResponse(session_id=session_id, response=check.message)
        raise HTTPException(status_code=400, detail=check.message)

    # Session errors (404/409/410) are mapped by the shared exception handler.
    chat_session = validate_session_active(db=db, session_id=session_id, slide_activity=True)

    save_chat_message(db=db, session_id=session_id, role="user", content=payload.message)

    graph = request.app.state.graph
    # Every customer session maps to one LangGraph thread.
    config = {"configurable": {"thread_id": str(session_id)}}

    try:
        # With a checkpoint only the new message is needed; otherwise restore stored history.
        graph_state = await graph.aget_state(config)
        if graph_state.values:
            graph_messages = [HumanMessage(content=payload.message)]
        else:
            graph_messages = to_langchain_messages(get_chat_history(db=db, session_id=session_id, limit=None))

        cafe = db.get(Cafe, chat_session.cafe_id)
        cart = cart_service.cart_snapshot(db, session_id)

        result = await graph.ainvoke(
            {
                "user_query": payload.message,
                "messages": graph_messages,
                "selected_options": payload.selected_options,
                "cart_lines": [{"name": line.name, "allergens": line.allergens} for line in cart.lines],
                "cafe_id": chat_session.cafe_id,
                "cafe_name": cafe.name if cafe else "our cafe",
                "cafe_tagline": cafe.tagline if cafe else None,
                "cafe_cuisine": cafe.cuisine if cafe else None,
            },
            config=config,
        )

        response_text = result.get("response")
        if not isinstance(response_text, str) or not response_text.strip():
            raise RuntimeError("LangGraph did not return a valid response.")

        # Output guardrails run before the reply is stored or returned.
        response_text = validate_output(response_text)
        save_chat_message(db=db, session_id=session_id, role="assistant", content=response_text)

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
            for item in result.get("retrieved_items") or []
            if "id" in item and "name" in item
        ]

        options = result.get("options")
        return ChatResponse(
            session_id=session_id,
            response=response_text,
            suggestions=suggestions,
            options=SelectableOptionGroup.model_validate(options) if options else None,
            cart=cart,
        )

    except Exception as exc:
        logger.exception("Chat processing failed for session %s", session_id)
        raise HTTPException(
            status_code=503,
            detail="Unable to process your message right now. Please try again.",
        ) from exc
