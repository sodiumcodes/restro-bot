"""Errors raised while creating or validating customer sessions."""


class SessionError(Exception):
    """Base class for session errors."""


class InvalidCafeError(SessionError):
    """A session was requested for an unknown cafe_id."""


class SessionNotFoundError(SessionError):
    """The requested session does not exist."""


class SessionExpiredError(SessionError):
    """The session passed its idle timeout."""


class SessionCompletedError(SessionError):
    """An order was already placed for this session."""


class SessionClosedError(SessionError):
    """The session was closed by the customer."""
