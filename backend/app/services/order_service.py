"""Order service managing checkout, DB price revalidation, cancellation, and idempotency."""
import hashlib, json, secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.core.config import settings
from app.database.models import Cafe, Cart, ChatSession, MenuItem, Order, OrderIdempotency, OrderItem
from app.schemas.order_schema import OrderItemResponse, OrderResponse
from app.services import cart_service, session_service

class OrderError(Exception): """Base order error."""
class OrderSessionNotFoundError(OrderError): """Session not found."""
class OrderSessionClosedError(OrderError): """Order already placed for session."""
class OrderSessionExpiredError(OrderError): """Session expired due to inactivity."""
class OrderNotFoundError(OrderError): """Order not found."""
class OrderForbiddenError(OrderError): """Invalid or missing order access token."""
class OrderCancelError(OrderError): """Order cannot be cancelled."""
class EmptyCartError(OrderError): """Cart is empty."""
class IdempotencyConflictError(OrderError): """Key reused with different payload."""
class StaleCartError(OrderError):
    """Raised when cart version differs from client confirmation."""
    def __init__(self, current_cart):
        self.current_cart = current_cart
        super().__init__("Stale cart version.")

class ItemUnavailableError(OrderError):
    """Raised when cart items can no longer be ordered; carries the cart so the client can fix it."""
    def __init__(self, current_cart):
        self.current_cart = current_cart
        names = ", ".join(line.name for line in current_cart.unavailable_lines)
        verb, them = ("is", "it") if len(current_cart.unavailable_lines) == 1 else ("are", "them")
        super().__init__(f"Sorry, {names} {verb} no longer available. Please remove {them} from your cart to continue.")


def _get_db_now(db: Session) -> datetime:
    """Fetch current UTC timestamp from PostgreSQL (with UTC fallback for mocked DBs)."""
    val = db.scalar(select(func.now()))
    if isinstance(val, datetime):
        return val if val.tzinfo else val.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc)


def _hash_request(data: dict) -> str:
    # Produce consistent SHA256 digest of normalized request fields
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()

def _format_order(order: Order, server_time: datetime | None = None) -> OrderResponse:
    # Snapshot past items and line amounts accurately
    items = [OrderItemResponse(
        menu_item_id=i.menu_item_id, 
        item_name=i.item_name, 
        unit_price=i.unit_price,
        quantity=i.quantity, 
        line_total=i.line_total, 
        special_request=i.special_request

    ) for i in order.items]

    created_at = order.created_at
    if isinstance(created_at, datetime) and created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)

    cancelled_at = getattr(order, "cancelled_at", None)
    if isinstance(cancelled_at, datetime) and cancelled_at.tzinfo is None:
        cancelled_at = cancelled_at.replace(tzinfo=timezone.utc)

    cancel_deadline = (
        created_at + timedelta(seconds=settings.ORDER_CANCEL_WINDOW_SECONDS)
        if isinstance(created_at, datetime)
        else None
    )

    return OrderResponse(
        order_id=order.id, 
        status=order.status, 
        order_type=order.order_type,
        table_number=order.table_number, 
        contact=order.contact, 
        total=order.total_amount, 
        items=items,
        access_token=getattr(order, "access_token", None) or None,
        created_at=created_at if isinstance(created_at, datetime) else None,
        cancelled_at=cancelled_at if isinstance(cancelled_at, datetime) else None,
        cancel_deadline=cancel_deadline,
        server_time=server_time or datetime.now(timezone.utc),
    )


def _lock_session(db: Session, session_id: UUID) -> ChatSession | None:
    # Row lock held until commit/rollback, so confirms for one session run one at a time.
    stmt = (
        select(ChatSession)
        .where(ChatSession.id == session_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return db.execute(stmt).scalar_one_or_none()


def _replay_order(db: Session, session_id: UUID, idempotency_key: str, req_hash: str) -> OrderResponse | None:
    """Return the order already placed under this key, or None if the key is unused."""
    record = db.scalar(select(OrderIdempotency).where(
        OrderIdempotency.session_id == session_id,
        OrderIdempotency.idempotency_key == idempotency_key
    ))
    if not record:
        return None
    if record.request_hash != req_hash:
        raise IdempotencyConflictError("Idempotency key reused with different request payload.")
    return _format_order(record.order)


def create_order(db: Session, session_id: UUID, order_type: str, cart_version: int,
                 table_number: str | None, contact: str | None, idempotency_key: str) -> OrderResponse:
    """Place an order from the session's cart in a single locked transaction."""
    req_hash = _hash_request({
        "session_id": str(session_id),
        "order_type": order_type,
        "table": table_number,
        "contact": contact
    })

    try:
        return _create_order_locked(
            db, session_id, order_type, cart_version, table_number, contact, idempotency_key, req_hash
        )
    except IntegrityError:
        # The unique key is the last line of defence: hand back the winner's order.
        db.rollback()
        replay = _replay_order(db, session_id, idempotency_key, req_hash)
        if replay is None:
            raise
        return replay
    except Exception:
        # Release row locks as soon as a confirm is rejected.
        db.rollback()
        raise


def _create_order_locked(db: Session, session_id: UUID, order_type: str, cart_version: int,
                         table_number: str | None, contact: str | None, idempotency_key: str,
                         req_hash: str) -> OrderResponse:
    # Nothing here may commit before the final commit, or the locks are released early.

    # 1. Lock the session and validate it exists
    chat_session = _lock_session(db, session_id)
    if not chat_session:
        raise OrderSessionNotFoundError(f"Session {session_id} not found.")

    # 2. Check idempotency record (must allow retries even if session completed)
    replay = _replay_order(db, session_id, idempotency_key, req_hash)
    if replay is not None:
        return replay

    # 3. Check session lifecycle status (completed, closed, expired)
    try:
        session_service.validate_session_active(db, session_id, slide_activity=False)
    except session_service.SessionExpiredError as e:
        raise OrderSessionExpiredError(str(e))
    except (session_service.SessionCompletedError, session_service.SessionClosedError) as e:
        raise OrderSessionClosedError(str(e))

    # 4. Validate cart lines and concurrency version
    cart = db.get(Cart, session_id, with_for_update=True, populate_existing=True)
    lines_data = cart.state.get("lines", []) if cart else []

    if not lines_data: 
        raise EmptyCartError("Cannot place order with an empty cart.")

    if not cart or cart.version != cart_version:
        raise StaleCartError(cart_service.get_cart(db, session_id))

    # 5. Re-check item availability and recalculate totals strictly from DB
    item_ids = [l["item_id"] for l in lines_data]
    menu_items = {
            m.id: m 
            for m in db.scalars(select(MenuItem)
            .where(MenuItem.id.in_(item_ids))).all()
        }
    current_cart = cart_service.build_cart_response(
        session_id, cart.version, lines_data, db, cafe_id=chat_session.cafe_id
    )
    if current_cart.unavailable_lines:
        raise ItemUnavailableError(current_cart)

    order_items_to_create, total_amount = [], Decimal("0.00")

    for l in lines_data:
        m = menu_items[l["item_id"]]
        unit_price = Decimal(str(m.price))
        line_tot = unit_price * l["quantity"]
        total_amount += line_tot
        order_items_to_create.append(OrderItem(
            menu_item_id=m.id, 
            item_name=m.name, 
            unit_price=unit_price,
            quantity=l["quantity"], 
            special_request=l.get("special_request"), 
            line_total=line_tot
        ))

    # 6. Atomically persist order, items, idempotency key, complete session, and clear cart
    cafe = db.get(Cafe, chat_session.cafe_id) if getattr(chat_session, "cafe_id", None) else None
    access_token = secrets.token_urlsafe(32)
    order = Order(
        session_id=session_id,
        cafe_id=getattr(chat_session, "cafe_id", None),
        cafe_name=cafe.name if cafe else None,
        order_type=order_type, 
        table_number=table_number,
        contact=contact, 
        status="placed", 
        total_amount=total_amount, 
        items=order_items_to_create,
        access_token=access_token,
    )
    db.add(order)
    db.flush()
    db.add(OrderIdempotency(session_id=session_id, 
                            idempotency_key=idempotency_key, 
                            request_hash=req_hash, 
                            order_id=order.id)
                        )
    cart.state, cart.version = {"lines": []}, cart.version + 1

    # Mark session completed and clear active_order_id in the same transaction
    chat_session.status = "completed"
    chat_session.active_order_id = None

    db.commit()
    db.refresh(order)
    return _format_order(order, server_time=_get_db_now(db))


def _verify_order_access(order: Order | None, order_id: int, access_token: str) -> Order:
    if not order:
        raise OrderNotFoundError(f"Order #{order_id} not found.")
    if not access_token or not order.access_token or not secrets.compare_digest(order.access_token, access_token):
        raise OrderForbiddenError("Invalid or missing order access token.")
    return order


def get_order_for_customer(db: Session, order_id: int, access_token: str) -> OrderResponse:
    """Retrieve a single order for the customer using its per-order access token."""
    order = _verify_order_access(db.get(Order, order_id), order_id, access_token)
    return _format_order(order, server_time=_get_db_now(db))


def cancel_order(db: Session, order_id: int, access_token: str) -> OrderResponse:
    """Cancel an order within ORDER_CANCEL_WINDOW_SECONDS if still in 'placed' status."""
    stmt = select(Order).where(Order.id == order_id).with_for_update()
    scalar_order = db.scalar(stmt)
    order = scalar_order if isinstance(scalar_order, Order) else db.get(Order, order_id)
    order = _verify_order_access(order, order_id, access_token)

    db_now = _get_db_now(db)

    # Idempotent: already cancelled returns current order without error
    if order.status == "cancelled":
        return _format_order(order, server_time=db_now)

    if order.status != "placed":
        raise OrderCancelError("Order is already being prepared and can no longer be cancelled.")

    created_at = order.created_at
    if isinstance(created_at, datetime):
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        if (db_now - created_at) > timedelta(seconds=settings.ORDER_CANCEL_WINDOW_SECONDS):
            raise OrderCancelError("Cancellation window has expired.")

    order.status = "cancelled"
    order.cancelled_at = db_now
    db.commit()
    db.refresh(order)
    return _format_order(order, server_time=db_now)
