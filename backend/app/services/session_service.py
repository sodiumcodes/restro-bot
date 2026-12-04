"""
Session service for Cafe Chatbot.

Responsibilities:
    - Create new chat sessions.
    - Retrieve existing chat sessions.
    - Validate session IDs.
    - Update session activity timestamps.
"""
import logging
from datetime import datetime, timedelta, timezone
from uuid import UUID
from sqlalchemy import select, update
from sqlalchemy.orm import Session as DBSession
from app.core.config import settings
from app.database.models.cafe import Cafe
from app.database.models.session import ChatSession


logger = logging.getLogger(__name__)

# Conversation state that must outlive the in-memory checkpointer.
PREFERENCE_KEYS = (
    "dietary_preference",
    "allergy_status",
    "allergens",
    "allergens_confirmed",
    "dietary_asked",
    "allergens_asked",
)

class InvalidCafeError(Exception):
    """Raised when a session is requested for an unknown cafe_id."""

class SessionNotFoundError(Exception):
    """Raised when the requested chat session does not exist."""

class SessionExpiredError(Exception):
    """Raised when the chat session has expired due to idle timeout."""

class SessionCompletedError(Exception):
    """Raised when the chat session is already completed with an order."""

class SessionClosedError(Exception):
    """Raised when the chat session is manually closed."""

def create_chat_session(db: DBSession, cafe_id: str) -> ChatSession:
    """
    Create and persist a new customer chat session scoped to one cafe.
    Args:
        db: Active database session.
        cafe_id: Identifier of the cafe the session belongs to.
    Returns:
        Newly created ChatSession object.
    """
    normalized_cafe_id = cafe_id.strip()
    cafe = db.get(Cafe, normalized_cafe_id)
    if cafe is None:
        raise InvalidCafeError(f"Cafe '{normalized_cafe_id}' not found.")

    chat_session = ChatSession(cafe_id=cafe.cafe_id)
    try:
        db.add(chat_session)
        db.commit()
        db.refresh(chat_session)
        logger.info(
            "Created chat session %s",
            chat_session.id,
        )
        return chat_session

    except Exception:
        db.rollback()
        logger.exception("Failed to create chat session")
        raise


def get_chat_session(
    db: DBSession,
    session_id: UUID,
) -> ChatSession | None:
    """
    Retrieve a chat session using its UUID.
    Args:
        db: Active database session.
        session_id: Unique session identifier.
    Returns:
        ChatSession if found, otherwise None.
    """

    statement = select(ChatSession).where(
        ChatSession.id == session_id
    )

    res = db.execute(statement)
    if hasattr(res, "scalar_one_or_none"):
        return res.scalar_one_or_none()
    return None


def update_session_activity(
    db: DBSession,
    session_id: UUID,
) -> ChatSession:
    """
    Update the last_active timestamp of a chat session.
    Uses timezone-aware UTC timestamps for consistency.
    """

    chat_session = get_chat_session(
        db=db,
        session_id=session_id,
    )

    if chat_session is None:
        raise SessionNotFoundError(
            f"Chat session '{session_id}' does not exist."
        )

    try:
        chat_session.last_active = datetime.now(timezone.utc)

        db.commit()
        db.refresh(chat_session)

        return chat_session

    except Exception:
        db.rollback()

        logger.exception(
            "Failed to update activity for session %s",
            session_id,
        )

        raise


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


def pick_preferences(state: dict) -> dict:
    """Return only the preference entries of a conversation state."""
    return {key: state[key] for key in PREFERENCE_KEYS if key in state}


def load_preferences(chat_session: ChatSession) -> dict:
    """Saved preferences of a session, or an empty dict if none were saved."""
    saved = getattr(chat_session, "preferences", None)
    return pick_preferences(saved) if isinstance(saved, dict) else {}


def save_preferences(db: DBSession, session_id: UUID, state: dict) -> None:
    """Persist the preferences held in the conversation state."""
    preferences = pick_preferences(state)
    if not preferences:
        return
    try:
        db.execute(
            update(ChatSession)
            .where(ChatSession.id == session_id)
            .values(preferences=preferences)
        )
        db.commit()
    except Exception:
        db.rollback()
        raise


def close_chat_session(
    db: DBSession,
    session_id: UUID,
) -> ChatSession:
    """
    Idempotently close a session and clear active_order_id.
    Does not delete orders or cart history.
    """
    chat_session = get_chat_session(db=db, session_id=session_id)
    if chat_session is None:
        raise SessionNotFoundError(f"Chat session '{session_id}' does not exist.")

    if chat_session.status != "completed":
        chat_session.status = "closed"
    chat_session.active_order_id = None

    try:
        db.commit()
        db.refresh(chat_session)
        return chat_session
    except Exception:
        db.rollback()
        logger.exception("Failed to close session %s", session_id)
        raise
