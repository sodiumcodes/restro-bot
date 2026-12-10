"""Errors raised by staff authentication and order management."""


class StaffError(Exception):
    """Base class for staff errors."""


class StaffAuthError(StaffError):
    """Staff login credentials are invalid."""


class InvalidStatusTransitionError(StaffError):
    """The requested order status change is not permitted."""
