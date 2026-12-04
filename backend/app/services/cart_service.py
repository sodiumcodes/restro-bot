import copy
from decimal import Decimal
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified
from app.core.config import settings
from app.database.models import Cart, ChatSession, MenuItem, Order
from app.services import session_service
from app.services.session_service import SessionNotFoundError
from app.schemas.cart_schema import CartLineResponse, CartResponse, UnavailableCartLine

# Base exception for all cart-related errors.
class CartError(Exception):
    """Base cart error."""
    
class SessionClosedError(CartError):
    """Raised when an order has already been placed for the session."""

class SessionExpiredError(CartError):
    """Raised when the session has expired due to inactivity."""

class MenuItemError(CartError):
    """Raised when a menu item is invalid, unavailable, or violates cart limits."""

class StaleCartVersionError(CartError):
    """Raised when the client's cart version does not match the latest DB version."""
    def __init__(self, current_cart: CartResponse):
        # Store the latest cart so the client can refresh its outdated state.
        self.current_cart = current_cart
        super().__init__("Stale cart version.")

def _validate_session(db: Session, session_id: UUID) -> None:
    """Verify that the session exists, is active, and has not timed out or completed."""
    try:
        session_service.validate_session_active(db, session_id, slide_activity=True)
    except session_service.SessionNotFoundError:
        raise SessionNotFoundError(f"Session {session_id} not found.")
    except session_service.SessionExpiredError as e:
        raise SessionExpiredError(str(e))
    except (session_service.SessionCompletedError, session_service.SessionClosedError) as e:
        raise SessionClosedError(str(e))

def build_cart_response( session_id: UUID, version: int, lines_data: list[dict], db: Session,
                         cafe_id: str | None = None )-> CartResponse:
    """Build the cart response using current menu item details and DB prices."""

    # Return an empty cart with a zero total when no items exist.
    if not lines_data:
        return CartResponse(
            session_id=session_id,
            version=version,
            lines=[],
            total=Decimal("0.00")
        )

    # Fetch all menu items in one query to avoid individual DB queries per item.
    item_ids = [l["item_id"] for l in lines_data]
    items = {
        m.id: m
        for m in db.scalars(
            select(MenuItem).where(MenuItem.id.in_(item_ids))
        ).all()
    }

    lines, unavailable, total = [], [], Decimal("0.00")

    for l in lines_data:
        item = items.get(l["item_id"])

        # Listed apart and left out of the total, so the customer can see and remove them.
        other_cafe = bool(item and cafe_id and item.cafe_id != cafe_id)
        if not item or other_cafe or item.deleted_at or not item.is_available:
            # Never reveal another cafe's dish name.
            name = item.name if item and not other_cafe else "An item no longer on the menu"
            unavailable.append(UnavailableCartLine(item_id=l["item_id"], name=name))
            continue

        # Calculate the line total using the current database price.
        line_tot = Decimal(str(item.price)) * l["quantity"]
        total += line_tot

        # Convert stored cart data into the response schema.
        lines.append(
            CartLineResponse(
                item_id=item.id,
                name=item.name,
                quantity=l["quantity"],
                unit_price=Decimal(str(item.price)),
                line_total=line_tot,
                special_request=l.get("special_request"),
                allergens=item.allergens or [],
            )
        )

    # Return the cart with its calculated total and current version.
    return CartResponse(
        session_id=session_id,
        version=version,
        lines=lines,
        total=total,
        unavailable_lines=unavailable
    )

def _create_cart_if_missing(db: Session, session_id: UUID) -> None:
    """Insert an empty cart unless the session already has one."""
    # ON CONFLICT lets parallel first requests share one row instead of colliding.
    db.execute(
        insert(Cart)
        .values(session_id=session_id, state={"lines": []}, version=1)
        .on_conflict_do_nothing(index_elements=[Cart.session_id])
    )

def get_cart(db: Session, session_id: UUID) -> CartResponse:
    """Retrieve the cart, creating an empty one if it does not exist."""

    # Ensure the session is valid before accessing its cart.
    _validate_session(db, session_id)
    cart = db.get(Cart, session_id)

    # Initialize a new cart with version 1 when no cart exists.
    if not cart:
        _create_cart_if_missing(db, session_id)
        db.commit()
        cart = db.get(Cart, session_id)

    # Build the response using the latest menu item details.
    return build_cart_response(
        session_id,
        cart.version,
        cart.state.get("lines", []),
        db
    )

def add_item(
    db: Session,
    session_id: UUID,
    item_id: int,
    quantity: int,
    special_request: str | None,
    expected_version: int
) -> CartResponse:
    """Add an item to the cart or increase its existing quantity."""

    # Verify that the requested menu item exists and is not soft-deleted.
    item = db.get(MenuItem, item_id)

    if not item or item.deleted_at:
        raise MenuItemError(f"Menu item {item_id} not found.")

    # Reject items that belong to a different cafe than the session.
    chat_session = session_service.get_chat_session(db, session_id)
    if chat_session and item.cafe_id != chat_session.cafe_id:
        raise MenuItemError(f"Menu item '{item.name}' does not belong to this cafe.")

    # Prevent unavailable menu items from being added to the cart.
    if not item.is_available:
        raise MenuItemError(f"Menu item '{item.name}' is currently unavailable.")

    # Validate the requested quantity against the configured cart limit.
    if quantity < 1 or quantity > settings.CART_MAX_QUANTITY:
        raise MenuItemError(
            f"Quantity must be between 1 and {settings.CART_MAX_QUANTITY}."
        )

    def mutate(lines: list[dict]) -> list[dict]:
        """Add a new cart line or update the quantity of an existing line."""

        for l in lines:
            if l["item_id"] == item_id:

                # Ensure the combined quantity does not exceed the cart limit.
                if l["quantity"] + quantity > settings.CART_MAX_QUANTITY:
                    raise MenuItemError(
                        f"Total exceeds limit {settings.CART_MAX_QUANTITY}."
                    )

                # Increase the existing item's quantity.
                l["quantity"] += quantity

                # Update the special request only when a new value is provided.
                if special_request is not None:
                    l["special_request"] = special_request

                return lines

        # Add a new entry when the item is not already present in the cart.
        lines.append({
            "item_id": item_id,
            "quantity": quantity,
            "special_request": special_request
        })

        return lines

    # Apply the mutation through the shared version-checking mechanism.
    return _mutate_cart(db, session_id, expected_version, mutate)

def update_item(
    db: Session,
    session_id: UUID,
    item_id: int,
    quantity: int | None,
    special_request: str | None,
    expected_version: int
) -> CartResponse:
    """Update an existing item's quantity or special request."""

    # Prevent quantities above the configured maximum.
    if quantity is not None and quantity > settings.CART_MAX_QUANTITY:
        raise MenuItemError(
            f"Quantity cannot exceed {settings.CART_MAX_QUANTITY}."
        )

    def mutate(lines: list[dict]) -> list[dict]:
        """Locate the target item and apply the requested updates."""

        # Find the cart line corresponding to the requested menu item.
        target = next(
            (l for l in lines if l["item_id"] == item_id),
            None
        )

        # An item must already exist in the cart before it can be updated.
        if not target:
            raise MenuItemError(f"Item {item_id} not in cart.")

        # A quantity of zero means the item should be removed.
        if quantity == 0:
            return [l for l in lines if l["item_id"] != item_id]

        # Update quantity only when a new quantity is provided.
        if quantity is not None:
            target["quantity"] = quantity

        # Update or clear the special request when a value is provided.
        if special_request is not None:
            target["special_request"] = special_request or None

        return lines

    # Apply the update while checking for concurrent cart modifications.
    return _mutate_cart(db, session_id, expected_version, mutate)

def _mutate_cart(
    db: Session,
    session_id: UUID,
    expected_version: int,
    mutate_fn
) -> CartResponse:
    """Apply a cart modification after checking the client's expected version."""

    # Validate the session before allowing cart modifications.
    _validate_session(db, session_id)

    try:
        _create_cart_if_missing(db, session_id)

        # Lock the row so the version check and the write cannot be interleaved.
        # populate_existing discards any copy read before the lock was held.
        cart = db.get(Cart, session_id, with_for_update=True, populate_existing=True)

        # Prevent overwriting changes made by another request or client.
        if cart.version != expected_version:
            # Return the latest cart state so the client can resolve the conflict.
            raise StaleCartVersionError(
                build_cart_response(
                    session_id,
                    cart.version,
                    cart.state.get("lines", []),
                    db
                )
            )

        # Deepcopy lines so mutations do not mutate in-place before dirty check
        new_lines = mutate_fn(copy.deepcopy(cart.state.get("lines", [])))

        # Save the updated cart state and explicitly flag JSONB column as modified
        cart.state = {"lines": new_lines}
        flag_modified(cart, "state")
        # Kept locally: re-reading after commit could pick up a later request's version.
        new_version = cart.version + 1
        cart.version = new_version

        # Persist the changes to the database.
        db.commit()
    except Exception:
        # Release the row lock straight away.
        db.rollback()
        raise

    # Return the updated cart with recalculated totals.
    return build_cart_response(session_id, new_version, new_lines, db)

def remove_item(
    db: Session,
    session_id: UUID,
    item_id: int,
    expected_version: int
) -> CartResponse:
    """Remove an item by reusing the update operation with quantity zero."""

    return update_item(
        db,
        session_id,
        item_id,
        quantity=0,
        special_request=None,
        expected_version=expected_version
    )

def clear_cart(
    db: Session,
    session_id: UUID,
    expected_version: int
) -> CartResponse:
    """Remove all items from the cart while preserving its version history."""

    # Replace the existing cart lines with an empty list.
    return _mutate_cart(
        db,
        session_id,
        expected_version,
        lambda _: []
    )