"""Tests for session lifecycle, TTL idle expiry, close session, and order token."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import MagicMock
from uuid import uuid4
import pytest
from app.database.models import ChatSession, MenuItem, Order, OrderIdempotency, Cart
from app.errors.order_error import OrderForbiddenError
from app.errors.session_error import SessionCompletedError, SessionExpiredError
from app.services import session_service, order_service


def test_validate_session_active_success():
    db = MagicMock()
    sid = uuid4()
    session = ChatSession(id=sid, status="active", last_active=datetime.now(timezone.utc))
    db.execute.return_value.scalar_one_or_none.return_value = session

    active_sess = session_service.validate_session_active(db, sid)
    assert active_sess.status == "active"
    db.commit.assert_called_once()


def test_validate_session_idle_ttl_expired():
    db = MagicMock()
    sid = uuid4()
    old_time = datetime.now(timezone.utc) - timedelta(minutes=130)
    session = ChatSession(id=sid, status="active", last_active=old_time)
    db.execute.return_value.scalar_one_or_none.return_value = session

    with pytest.raises(SessionExpiredError):
        session_service.validate_session_active(db, sid)

    assert session.status == "expired"
    db.commit.assert_called_once()


def test_validate_session_completed_rejected():
    db = MagicMock()
    sid = uuid4()
    session = ChatSession(id=sid, status="completed", last_active=datetime.now(timezone.utc))
    db.execute.return_value.scalar_one_or_none.return_value = session

    with pytest.raises(SessionCompletedError):
        session_service.validate_session_active(db, sid)


def test_close_chat_session():
    db = MagicMock()
    sid = uuid4()
    session = ChatSession(id=sid, status="active", last_active=datetime.now(timezone.utc))
    db.execute.return_value.scalar_one_or_none.return_value = session

    closed = session_service.close_chat_session(db, sid)
    assert closed.status == "closed"
    db.commit.assert_called_once()


def test_order_creates_access_token_and_completes_session():
    db = MagicMock()
    sid = uuid4()
    session = ChatSession(id=sid, status="active", last_active=datetime.now(timezone.utc))
    db.execute.return_value.scalar_one_or_none.return_value = session
    db.get.side_effect = lambda model, id_, **_: session if model is ChatSession else (
        Cart(session_id=sid, state={"lines": [{"item_id": 1, "quantity": 1}]}, version=1) if model is Cart else None
    )
    db_now = datetime.now(timezone.utc)
    # No existing idempotency record; SELECT now() returns DB time.
    db.scalar.side_effect = lambda stmt: db_now if "now()" in str(stmt).lower() else None
    item = MenuItem(id=1, name="Coffee", price=Decimal("100.00"), is_available=True, deleted_at=None)
    db.scalars.return_value.all.return_value = [item]
    def _add(obj):
        if hasattr(obj, "id") and not obj.id:
            obj.id = 101
    db.add.side_effect = _add

    res = order_service.create_order(
        db=db,
        session_id=sid,
        order_type="dine_in",
        cart_version=1,
        table_number="T-1",
        contact=None,
        idempotency_key="key-123",
    )

    assert res.order_id == 101
    assert res.access_token is not None
    assert len(res.access_token) > 20
    assert session.status == "completed"
    assert res.server_time == db_now


def test_get_order_for_customer_security():
    db = MagicMock()
    order = Order(
        id=42,
        order_type="dine_in",
        table_number="T-1",
        status="placed",
        total_amount=Decimal("100.00"),
        access_token="secret-token-abc",
        items=[],
    )
    db.get.return_value = order

    # Correct token
    res = order_service.get_order_for_customer(db, 42, "secret-token-abc")
    assert res.order_id == 42

    # Wrong token
    with pytest.raises(OrderForbiddenError):
        order_service.get_order_for_customer(db, 42, "wrong-token")

    # Missing token
    with pytest.raises(OrderForbiddenError):
        order_service.get_order_for_customer(db, 42, "")
