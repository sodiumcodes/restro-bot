"""
Session service for Cafe Chatbot.

Responsibilities:
    - Create new chat sessions.
    - Retrieve existing chat sessions.
    - Validate session status and idle expiry.
    - Close sessions.
"""
import logging
from datetime import datetime, timedelta, timezone
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession
from app.core.config import settings
from app.database.models.cafe import Cafe
from app.database.models.session import ChatSession
from app.errors.session_error import (
    InvalidCafeError,
    SessionClosedError,
    SessionCompletedError,
    SessionExpiredError,
    SessionNotFoundError,
)

logger = logging.getLogger(__name__)


def create_chat_session(db: DBSession, cafe_id: str) -> ChatSession:
    """Create and persist a new customer chat session scoped to one cafe."""
    normalized_cafe_id = cafe_id.strip()
    cafe = db.get(Cafe, normalized_cafe_id)
    if cafe is None:
        raise InvalidCafeError(f"Cafe '{normalized_cafe_id}' not found.")

    chat_session = ChatSession(cafe_id=cafe.cafe_id)
    try:
        db.add(chat_session)
        db.commit()
        db.refresh(chat_session)
        logger.info("Created chat session %s", chat_session.id)
        return chat_session
    except Exception:
        db.rollback()
        logger.exception("Failed to create chat session")
        raise


def get_chat_session(db: DBSession, session_id: UUID) -> ChatSession | None:
    """Retrieve a chat session by UUID, or None if it does not exist."""
    return db.execute(select(ChatSession).where(ChatSession.id == session_id)).scalar_one_or_none()


def validate_session_active(
    db: DBSession,
    session_id: UUID,
    slide_activity: bool = True,
) -> ChatSession:
    """
    Validate that a session exists, is active, and has not exceeded idle TTL.
    If expired, transitions status to 'expired'.
    If active and slide_activity=True, slides last_active forward to now.
    """
    chat_session = get_chat_session(db=db, session_id=session_id)
    if chat_session is None:
        raise SessionNotFoundError(f"Chat session '{session_id}' does not exist.")

    if chat_session.status == "completed":
        raise SessionCompletedError("This ordering session has already been completed.")
    if chat_session.status == "closed":
        raise SessionClosedError("This ordering session is closed.")
    if chat_session.status == "expired":
        raise SessionExpiredError("This ordering session has expired due to inactivity.")

    # Check idle TTL
    ttl_delta = timedelta(minutes=settings.SESSION_IDLE_TTL_MINUTES)
    now = datetime.now(timezone.utc)
    last_active = chat_session.last_active
    if isinstance(last_active, datetime):
        if last_active.tzinfo is None:
            last_active = last_active.replace(tzinfo=timezone.utc)

        if (now - last_active) > ttl_delta:
            chat_session.status = "expired"
            try:
                db.commit()
                db.refresh(chat_session)
            except Exception:
                db.rollback()
            raise SessionExpiredError("This ordering session has expired due to inactivity.")

    if slide_activity:
        try:
            chat_session.last_active = now
            db.commit()
            db.refresh(chat_session)
        except Exception:
            db.rollback()

    return chat_session


def close_chat_session(db: DBSession, session_id: UUID) -> ChatSession:
    """Idempotently close a session. Does not delete orders or cart history."""
    chat_session = get_chat_session(db=db, session_id=session_id)
    if chat_session is None:
        raise SessionNotFoundError(f"Chat session '{session_id}' does not exist.")

    if chat_session.status != "completed":
        chat_session.status = "closed"

    try:
        db.commit()
        db.refresh(chat_session)
        return chat_session
    except Exception:
        db.rollback()
        logger.exception("Failed to close session %s", session_id)
        raise
