"""Errors raised while placing, reading, or cancelling orders."""


class OrderError(Exception):
    """Base class for order errors."""


class OrderNotFoundError(OrderError):
    """The order does not exist (or is outside the caller's cafe)."""


class OrderForbiddenError(OrderError):
    """The order access token is missing or wrong."""


class OrderCancelError(OrderError):
    """The order can no longer be cancelled."""


class EmptyCartError(OrderError):
    """Checkout was attempted with an empty cart."""


class ItemUnavailableError(OrderError):
    """A cart item became unavailable before checkout."""


class IdempotencyConflictError(OrderError):
    """An idempotency key was reused with a different request."""
