"""Errors raised by cart mutations and checkout version checks."""
from app.schemas.cart_schema import CartResponse


class CartError(Exception):
    """Base class for cart errors."""


class CartValidationError(CartError):
    """The requested change is not allowed (unavailable item, quantity limit, wrong cafe, line missing)."""


class StaleCartError(CartError):
    """The client's cart version is older than the stored one."""

    def __init__(self, current_cart: CartResponse):
        # Carry the latest cart so the client can refresh instead of overwriting.
        self.current_cart = current_cart
        super().__init__("Stale cart version.")
