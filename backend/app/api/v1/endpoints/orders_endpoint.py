"""Orders API endpoints for Cafe Chatbot."""
from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session
from app.api.v1.router import order_router as router
from app.core.rate_limit import order_limiter
from app.database.connection import get_db
from app.schemas.order_schema import OrderCreateRequest, OrderResponse
from app.services.order_service import (
    create_order,
    get_order_for_customer,
    cancel_order,
    StaleCartError,
    EmptyCartError,
    IdempotencyConflictError,
    OrderSessionClosedError,
    OrderSessionExpiredError,
    OrderSessionNotFoundError,
    OrderNotFoundError,
    OrderForbiddenError,
    OrderCancelError,
    ItemUnavailableError,
)

def _handle_order_error(e: Exception) -> None:
    # Map domain exceptions to standard HTTP error responses
    if isinstance(e, StaleCartError):
        raise HTTPException(status_code=409, detail=e.current_cart.model_dump(mode="json"))
    if isinstance(e, OrderSessionExpiredError):
        raise HTTPException(status_code=410, detail=str(e))
    if isinstance(e, ItemUnavailableError):
        # Structured so the client can show which lines to remove without a second request.
        cart = e.current_cart.model_dump(mode="json")
        raise HTTPException(status_code=409, detail={
            "code": "item_unavailable",
            "message": str(e),
            "unavailable_items": cart["unavailable_lines"],
            "cart": cart,
        })
    if isinstance(e, (IdempotencyConflictError, OrderSessionClosedError, OrderCancelError)):
        raise HTTPException(status_code=409, detail=str(e))
    if isinstance(e, (OrderSessionNotFoundError, OrderNotFoundError)):
        raise HTTPException(status_code=404, detail=str(e))
    if isinstance(e, OrderForbiddenError):
        raise HTTPException(status_code=403, detail=str(e))
    if isinstance(e, EmptyCartError):
        raise HTTPException(status_code=422, detail=str(e))
    raise HTTPException(status_code=500, detail="Internal order processing error.")


@router.post("", response_model=OrderResponse, status_code=201)
def place_order(
    payload: OrderCreateRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
) -> OrderResponse:
    """Confirm and place an order using explicit checkout and idempotency."""
    order_limiter.check(request)
    if not idempotency_key or not idempotency_key.strip():
        raise HTTPException(status_code=422, detail="Idempotency-Key header is required.")

    try:
        return create_order(
            db=db,
            session_id=payload.session_id,
            order_type=payload.order_type,
            cart_version=payload.cart_version,
            table_number=payload.table_number,
            contact=payload.contact,
            idempotency_key=idempotency_key.strip(),
        )
    except Exception as e:
        _handle_order_error(e)


@router.get("/{order_id}", response_model=OrderResponse)
def get_customer_order(
    order_id: int,
    request: Request,
    order_token: str | None = Header(default=None, alias="X-Order-Token"),
    db: Session = Depends(get_db),
) -> OrderResponse:
    """Retrieve an order for the customer using per-order cryptographic token."""
    order_limiter.check(request)
    if not order_token or not order_token.strip():
        raise HTTPException(status_code=401, detail="X-Order-Token header is required.")
    try:
        return get_order_for_customer(db=db, order_id=order_id, access_token=order_token.strip())
    except Exception as e:
        _handle_order_error(e)


@router.post("/{order_id}/cancel", response_model=OrderResponse)
def cancel_customer_order(
    order_id: int,
    request: Request,
    order_token: str | None = Header(default=None, alias="X-Order-Token"),
    db: Session = Depends(get_db),
) -> OrderResponse:
    """Cancel an order within the allowed window using per-order cryptographic token."""
    order_limiter.check(request)
    if not order_token or not order_token.strip():
        raise HTTPException(status_code=401, detail="X-Order-Token header is required.")
    try:
        return cancel_order(db=db, order_id=order_id, access_token=order_token.strip())
    except Exception as e:
        _handle_order_error(e)
