"""Tests for JWT staff authentication, cafe-scoped order management, availability, and review."""
from decimal import Decimal
from unittest.mock import MagicMock
import pytest
from fastapi import HTTPException
from app.core import security
from app.database.models import MenuItem, Order, StaffUser
from app.errors.menu_error import MenuItemNotFoundError
from app.errors.order_error import OrderNotFoundError
from app.errors.staff_error import InvalidStatusTransitionError, StaffAuthError
from app.services import staff_service


def test_jwt_auth_and_password_hashing(monkeypatch):
    monkeypatch.setattr(security.settings, "JWT_SECRET_KEY", "test-secret-key-at-least-32-chars")
    pw_hash = security.hash_password("s3cr3t")
    assert security.verify_password("s3cr3t", pw_hash) is True
    assert security.verify_password("wrong", pw_hash) is False

    token = security.create_staff_token("staff_cafe001", "CAFE001")
    assert security.verify_staff_token(f"Bearer {token}") == "CAFE001"

    with pytest.raises(HTTPException) as exc:
        security.verify_staff_token(None)
    assert exc.value.status_code == 401

    with pytest.raises(HTTPException) as exc:
        security.verify_staff_token("Bearer invalid.token.here")
    assert exc.value.status_code == 401


def test_authenticate_staff(monkeypatch):
    monkeypatch.setattr(security.settings, "JWT_SECRET_KEY", "test-secret-key-at-least-32-chars")
    db = MagicMock()
    db.scalar.return_value = StaffUser(id=1, cafe_id="CAFE002", username="staff_cafe002", password_hash=security.hash_password("pass123"))
    res = staff_service.authenticate_staff(db, "staff_cafe002", "pass123")
    assert res.cafe_id == "CAFE002"
    assert security.verify_staff_token(f"Bearer {res.access_token}") == "CAFE002"

    with pytest.raises(StaffAuthError):
        staff_service.authenticate_staff(db, "staff_cafe002", "badpass")


def test_order_listing_and_not_found():
    db = MagicMock()
    order = Order(id=1, cafe_id="CAFE001", status="placed", order_type="dine_in", table_number="3", total_amount=Decimal("100.00"), items=[])
    db.scalars.return_value.all.return_value = [order]
    orders = staff_service.list_orders(db, cafe_id="CAFE001", status="placed")
    assert len(orders) == 1 and orders[0].order_id == 1

    db.scalar.return_value = None
    with pytest.raises(OrderNotFoundError):
        staff_service.get_order(db, 999, cafe_id="CAFE001")


def test_order_status_transitions():
    db = MagicMock()
    order = Order(id=1, cafe_id="CAFE001", status="placed", order_type="dine_in", table_number="3", total_amount=Decimal("100.00"), items=[])
    db.scalar.return_value = order
    res = staff_service.update_order_status(db, 1, "preparing", cafe_id="CAFE001")
    assert res.status == "preparing"
    with pytest.raises(InvalidStatusTransitionError):
        staff_service.update_order_status(db, 1, "placed", cafe_id="CAFE001")


def test_availability_toggle():
    db = MagicMock()
    item = MenuItem(id=1, cafe_id="CAFE001", name="Tea", price=Decimal("50.00"), diet_label="veg", is_available=True, inferred_fields=[], needs_review=False, deleted_at=None)
    db.scalar.return_value = item
    res = staff_service.toggle_item_availability(db, 1, False, cafe_id="CAFE001")
    assert res.is_available is False and item.is_available is False

    db.scalar.return_value = None
    with pytest.raises(MenuItemNotFoundError):
        staff_service.toggle_item_availability(db, 999, True, cafe_id="CAFE001")


def test_menu_review_and_content_hash():
    db = MagicMock()
    item = MenuItem(
        id=2, cafe_id="CAFE001", name="Pasta", description="Creamy pasta", price=Decimal("220.00"), category="Mains",
        diet_label="veg", diet_reason="Creamy pasta", allergens=["dairy"], is_available=True,
        inferred_fields=["diet_label"], needs_review=True, content_hash="old-hash", deleted_at=None,
    )
    db.scalar.return_value = item
    db.scalars.return_value.all.return_value = [item]
    assert len(staff_service.list_review_items(db, cafe_id="CAFE001")) == 1
    res, hash_changed = staff_service.review_menu_item(db, 2, {"diet_label": "veg", "allergens": ["dairy", "gluten"], "needs_review": False}, cafe_id="CAFE001")
    assert res.needs_review is False and "diet_label" not in res.inferred_fields and hash_changed is True


@pytest.mark.parametrize(
    "bad_secret",
    [None, "", "short-secret", "dev-staff-jwt-secret-change-in-prod"],
)
def test_jwt_rejects_missing_default_or_short_secret(monkeypatch, bad_secret):
    monkeypatch.setattr(security.settings, "JWT_SECRET_KEY", "valid-secret-key-at-least-32-chars")
    token = security.create_staff_token("staff_cafe001", "CAFE001")

    monkeypatch.setattr(security.settings, "JWT_SECRET_KEY", bad_secret)
    with pytest.raises(RuntimeError, match="at least 32 characters"):
        security.create_staff_token("staff_cafe001", "CAFE001")
    with pytest.raises(HTTPException) as exc_info:
        security.verify_staff_token(f"Bearer {token}")
    assert exc_info.value.status_code == 401


def test_staff_login_is_rate_limited(monkeypatch):
    from fastapi.testclient import TestClient
    from app.api.v1.endpoints import staff_endpoint
    from app.core.rate_limit import RateLimiter
    from app.main import app

    limiter = RateLimiter("2/minute")
    monkeypatch.setattr(staff_endpoint, "staff_login_limiter", limiter)
    monkeypatch.setattr(
        staff_endpoint.staff_service,
        "authenticate_staff",
        lambda db, u, p: (_ for _ in ()).throw(staff_endpoint.staff_service.StaffAuthError("Invalid credentials")),
    )

    client = TestClient(app)
    for _ in range(2):
        res = client.post("/api/v1/staff/login", json={"username": "u", "password": "p"})
        assert res.status_code == 401

    res_limited = client.post("/api/v1/staff/login", json={"username": "u", "password": "p"})
    assert res_limited.status_code == 429
    assert "Retry-After" in res_limited.headers
