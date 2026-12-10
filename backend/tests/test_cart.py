"""Tests for cart service covering mutations, DB pricing, concurrency, and validation."""
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import MagicMock
from uuid import uuid4
import pytest
from app.database.models import Cart, ChatSession, MenuItem
from app.errors.cart_error import CartValidationError, StaleCartError
from app.errors.session_error import SessionCompletedError, SessionNotFoundError
from app.services import cart_service


def _mock_db(item=None, order_exists=False, session_exists=True, cart=None):
    db = MagicMock()
    # Mock session and existing order checks
    session_obj = ChatSession(
        id=uuid4(),
        status="completed" if order_exists else "active",
        last_active=datetime.now(timezone.utc)
    ) if session_exists else None

    db.execute.return_value.scalar_one_or_none.return_value = session_obj
    db.scalar.side_effect = lambda stmt: (
        (uuid4() if session_exists else None) if "sessions" in str(stmt).lower()
        else ((1 if order_exists else None) if "orders" in str(stmt).lower() else None)
    )
    db.get.side_effect = lambda model, id_, **_: item if model is MenuItem and item and item.id == id_ else (cart if model is Cart else None)
    db.scalars.return_value.all.return_value = [item] if item else []
    return db


def test_add_item_and_db_totals():
    sid, item = uuid4(), MenuItem(id=1, name="Coffee", price=Decimal("150.00"), is_available=True, deleted_at=None)
    cart = Cart(session_id=sid, state={"lines": []}, version=1)
    db = _mock_db(item=item, cart=cart)
    res = cart_service.add_item(db, sid, item_id=1, quantity=2, special_request="no sugar", expected_version=1)
    assert res.version == 2 and res.total == Decimal("300.00")
    assert res.lines[0].line_total == Decimal("300.00") and res.lines[0].special_request == "no sugar"


def test_update_item():
    sid, item = uuid4(), MenuItem(id=1, name="Coffee", price=Decimal("150.00"), is_available=True, deleted_at=None)
    cart = Cart(session_id=sid, state={"lines": [{"item_id": 1, "quantity": 1}]}, version=2)
    db = _mock_db(item=item, cart=cart)
    res = cart_service.update_item(db, sid, item_id=1, quantity=3, special_request="extra hot", expected_version=2)
    assert res.version == 3 and res.total == Decimal("450.00") and res.lines[0].quantity == 3


def test_remove_item():
    sid, item = uuid4(), MenuItem(id=1, name="Coffee", price=Decimal("150.00"), is_available=True, deleted_at=None)
    cart = Cart(session_id=sid, state={"lines": [{"item_id": 1, "quantity": 1}]}, version=2)
    db = _mock_db(item=item, cart=cart)
    res = cart_service.remove_item(db, sid, item_id=1, expected_version=2)
    assert res.version == 3 and len(res.lines) == 0 and res.total == Decimal("0.00")


def test_unavailable_item_rejected():
    sid, item = uuid4(), MenuItem(id=2, name="Cake", price=Decimal("200.00"), is_available=False, deleted_at=None)
    db = _mock_db(item=item, cart=Cart(session_id=sid, state={"lines": []}, version=1))
    with pytest.raises(CartValidationError, match="unavailable"):
        cart_service.add_item(db, sid, item_id=2, quantity=1, special_request=None, expected_version=1)


def test_max_quantity_rejected():
    sid, item = uuid4(), MenuItem(id=1, name="Coffee", price=Decimal("150.00"), is_available=True, deleted_at=None)
    db = _mock_db(item=item, cart=Cart(session_id=sid, state={"lines": []}, version=1))
    with pytest.raises(CartValidationError, match="between 1 and 10"):
        cart_service.add_item(db, sid, item_id=1, quantity=11, special_request=None, expected_version=1)


def test_stale_version_raises_409():
    sid, item = uuid4(), MenuItem(id=1, name="Coffee", price=Decimal("150.00"), is_available=True, deleted_at=None)
    cart = Cart(session_id=sid, state={"lines": [{"item_id": 1, "quantity": 1}]}, version=3)
    db = _mock_db(item=item, cart=cart)
    with pytest.raises(StaleCartError) as exc_info:
        cart_service.add_item(db, sid, item_id=1, quantity=1, special_request=None, expected_version=2)
    assert exc_info.value.current_cart.version == 3


def test_session_with_existing_order_rejected():
    sid = uuid4()
    db = _mock_db(order_exists=True)
    with pytest.raises(SessionCompletedError):
        cart_service.get_cart(db, sid)


def test_unknown_session_rejected():
    sid = uuid4()
    db = _mock_db(session_exists=False)
    with pytest.raises(SessionNotFoundError):
        cart_service.get_cart(db, sid)


def test_clear_special_request_with_empty_string():
    from app.schemas.cart_schema import CartItemUpdate

    payload = CartItemUpdate(item_id=1, special_request="   ", expected_version=2)
    assert payload.special_request == ""

    sid, item = uuid4(), MenuItem(id=1, name="Coffee", price=Decimal("150.00"), is_available=True, deleted_at=None)
    cart = Cart(session_id=sid, state={"lines": [{"item_id": 1, "quantity": 1, "special_request": "no sugar"}]}, version=2)
    db = _mock_db(item=item, cart=cart)
    res = cart_service.update_item(db, sid, item_id=1, quantity=None, special_request=payload.special_request, expected_version=2)
    assert res.lines[0].special_request is None


def test_unavailable_line_is_listed_without_price_and_can_be_removed():
    sid, item = uuid4(), MenuItem(id=1, name="Coffee", price=Decimal("150.00"), is_available=False, deleted_at=None)
    cart = Cart(session_id=sid, state={"lines": [{"item_id": 1, "quantity": 2}]}, version=2)
    db = _mock_db(item=item, cart=cart)

    listed = cart_service.get_cart(db, sid)
    assert listed.lines == [] and listed.total == Decimal("0.00")
    assert [(l.item_id, l.name) for l in listed.unavailable_lines] == [(1, "Coffee")]

    res = cart_service.remove_item(db, sid, item_id=1, expected_version=2)
    assert res.version == 3 and res.unavailable_lines == [] and cart.state["lines"] == []
