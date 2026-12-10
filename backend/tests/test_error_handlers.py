"""Domain errors map to HTTP status codes in one place."""
from decimal import Decimal
from uuid import uuid4
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.errors.cart_error import CartValidationError, StaleCartError
from app.errors.handlers import register_exception_handlers
from app.errors.menu_error import MenuItemNotFoundError
from app.errors.order_error import EmptyCartError, OrderForbiddenError
from app.errors.session_error import SessionCompletedError, SessionExpiredError, SessionNotFoundError
from app.errors.staff_error import StaffAuthError
from app.schemas.cart_schema import CartResponse


def _client_raising(exc: Exception) -> TestClient:
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/boom")
    def boom():
        raise exc

    return TestClient(app)


def test_status_codes():
    cases = [
        (SessionNotFoundError("x"), 404),
        (SessionExpiredError("x"), 410),
        (SessionCompletedError("x"), 409),
        (MenuItemNotFoundError("x"), 404),
        (CartValidationError("x"), 400),
        (EmptyCartError("x"), 422),
        (OrderForbiddenError("x"), 403),
        (StaffAuthError("x"), 401),
    ]
    for exc, status in cases:
        res = _client_raising(exc).get("/boom")
        assert res.status_code == status, exc
        assert res.json() == {"detail": "x"}


def test_stale_cart_returns_latest_cart():
    cart = CartResponse(session_id=uuid4(), version=7, lines=[], total=Decimal("0.00"))
    res = _client_raising(StaleCartError(cart)).get("/boom")
    assert res.status_code == 409
    assert res.json()["detail"]["version"] == 7
