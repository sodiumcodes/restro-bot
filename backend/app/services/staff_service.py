"""Staff service handling order tracking, menu availability, and inferred data review."""
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.security import create_staff_token, verify_password
from app.database.models import MenuItem, Order, StaffUser
from app.schemas.order_schema import OrderResponse
from app.schemas.staff_schema import MenuItemStaffResponse, StaffLoginResponse
from app.services.menu_service import calculate_content_hash
from app.services.order_service import _format_order

class StaffError(Exception):
    """Base staff error."""

class StaffAuthError(StaffError):
    """Raised when staff login credentials are invalid."""

class OrderNotFoundError(StaffError):
    """Raised when the requested order does not exist."""

class MenuItemNotFoundError(StaffError):
    """Raised when the requested menu item does not exist."""

class InvalidStatusTransitionError(StaffError):
    """Raised when an order status change is not permitted."""

# Defines the allowed status transitions for an order.
# Each status maps to a set of statuses it can transition into.
VALID_TRANSITIONS = {
    "placed": {"preparing", "completed"},
    "preparing": {"ready", "completed"},
    "ready": {"completed"},
    "completed": set(),  # Completed orders cannot transition further.
    "cancelled": set(),  # Cancelled orders cannot transition further.
}


def authenticate_staff(db: Session, username: str, password: str) -> StaffLoginResponse:
    """Authenticate a staff user and issue a cafe-scoped JWT."""
    user = db.scalar(select(StaffUser).where(StaffUser.username == username.strip()))
    if not user or not verify_password(password, user.password_hash):
        raise StaffAuthError("Invalid username or password.")
    token = create_staff_token(username=user.username, cafe_id=user.cafe_id)
    return StaffLoginResponse(access_token=token, cafe_id=user.cafe_id, username=user.username)


def get_order(db: Session, order_id: int, cafe_id: str) -> OrderResponse:
    """Retrieve a specific order scoped to the staff member's cafe."""
    order = db.scalar(select(Order).where(Order.id == order_id, Order.cafe_id == cafe_id))
    if not order:
        raise OrderNotFoundError(f"Order {order_id} not found.")
    return _format_order(order)


def list_orders(
    db: Session,
    cafe_id: str,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0
) -> list[OrderResponse]:
    """Retrieve cafe-scoped orders with optional status filtering and pagination."""
    stmt = (
        select(Order)
        .where(Order.cafe_id == cafe_id)
        .order_by(Order.created_at.desc())
        .offset(offset)
        .limit(limit)
    )
    if status:
        stmt = stmt.where(Order.status == status)
    return [_format_order(o) for o in db.scalars(stmt).all()]


def list_menu_items(
    db: Session,
    cafe_id: str,
    limit: int = 100,
    offset: int = 0
) -> list[MenuItemStaffResponse]:
    """Retrieve active cafe-scoped menu items with pagination."""
    stmt = (
        select(MenuItem)
        .where(MenuItem.cafe_id == cafe_id, MenuItem.deleted_at.is_(None))
        .order_by(MenuItem.id)
        .offset(offset)
        .limit(limit)
    )
    return [MenuItemStaffResponse.model_validate(m) for m in db.scalars(stmt).all()]


def update_order_status(
    db: Session,
    order_id: int,
    new_status: str,
    cafe_id: str,
) -> OrderResponse:
    """Update a cafe-scoped order's status after validating the transition under a row lock."""
    stmt = select(Order).where(Order.id == order_id, Order.cafe_id == cafe_id).with_for_update()
    scalar_order = db.scalar(stmt)
    order = scalar_order if isinstance(scalar_order, Order) else None
    if not order:
        raise OrderNotFoundError(f"Order {order_id} not found.")

    # Get the statuses allowed from the order's current status.
    # Return an empty set if the current status has no defined transitions.
    allowed = VALID_TRANSITIONS.get(order.status, set())

    # Prevent invalid status changes.
    if new_status not in allowed:
        raise InvalidStatusTransitionError(
            f"Cannot transition order from '{order.status}' to '{new_status}'."
        )

    # Update the order's status.
    order.status = new_status

    # Persist the status change to the database.
    db.commit()

    # Refresh the object to retrieve its latest database state.
    db.refresh(order)

    # Return the updated order in the standard response format.
    return _format_order(order)


def toggle_item_availability(
    db: Session,
    item_id: int,
    is_available: bool,
    cafe_id: str,
) -> MenuItemStaffResponse:
    """Enable or disable a cafe-scoped menu item without regenerating its embedding."""
    item = db.scalar(
        select(MenuItem).where(
            MenuItem.id == item_id,
            MenuItem.cafe_id == cafe_id,
            MenuItem.deleted_at.is_(None),
        )
    )

    # Raise an error if the item does not exist or has been deleted.
    if not item:
        raise MenuItemNotFoundError(f"Menu item {item_id} not found.")

    # Update availability so other services can immediately filter the item.
    item.is_available = is_available

    # Save the availability change.
    db.commit()

    # Refresh the object with the latest database values.
    db.refresh(item)

    # Return the updated menu item using the staff response schema.
    return MenuItemStaffResponse.model_validate(item)


def list_review_items(db: Session, cafe_id: str) -> list[MenuItemStaffResponse]:
    """Retrieve cafe-scoped menu items that require staff verification."""
    stmt = (
        select(MenuItem)
        .where(
            MenuItem.cafe_id == cafe_id,
            MenuItem.needs_review.is_(True),
            MenuItem.deleted_at.is_(None),
        )
        .order_by(MenuItem.id)
    )
    return [MenuItemStaffResponse.model_validate(m) for m in db.scalars(stmt).all()]


def review_menu_item(
    db: Session,
    item_id: int,
    updates: dict,
    cafe_id: str,
) -> tuple[MenuItemStaffResponse, bool]:
    """Allow staff to verify inferred menu fields and detect embedding changes."""
    item = db.scalar(
        select(MenuItem).where(
            MenuItem.id == item_id,
            MenuItem.cafe_id == cafe_id,
            MenuItem.deleted_at.is_(None),
        )
    )
    if not item:
        raise MenuItemNotFoundError(f"Menu item {item_id} not found.")

    allowed = {
        "allergens",
        "diet_label",
        "diet_reason",
        "category",
    }

    # Retrieve the fields whose values were originally inferred by the system.
    inferred = set(item.inferred_fields or [])

    # Apply staff corrections to the permitted fields.
    for field in allowed:
        if field in updates and updates[field] is not None:
            setattr(item, field, updates[field])

            # Remove corrected fields from the inferred fields list
            # because their values have now been explicitly reviewed.
            inferred.discard(field)

    # Save the remaining fields that still contain inferred values.
    item.inferred_fields = list(inferred)

    # Update the review flag. By default, the item is marked as reviewed.
    item.needs_review = updates.get("needs_review", False)

    # Embedding text only includes name, category, description, and allergens.
    item_dict = {
        "name": item.name,
        "description": item.description,
        "category": item.category,
        "allergens": item.allergens,
    }

    # Generate a hash representing the current semantic content.
    new_hash = calculate_content_hash(item_dict)

    # Determine whether the semantic content has changed.
    # The boolean indicates whether a new embedding needs to be generated.
    reembed_needed = new_hash != item.content_hash

    if reembed_needed:
        # Store the new hash so future checks use the updated content.
        item.content_hash = new_hash

        # Remove the old embedding because it represents outdated content.
        # The embedding generation process must create its replacement.
        if item.embedding:
            db.delete(item.embedding)

    # Persist staff corrections and any embedding-related changes.
    db.commit()

    # Refresh the item to retrieve its latest database state.
    db.refresh(item)

    # Return the updated menu item and whether re-embedding is required.
    return MenuItemStaffResponse.model_validate(item), reembed_needed
