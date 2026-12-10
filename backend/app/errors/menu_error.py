"""Errors about menu items."""


class MenuItemNotFoundError(Exception):
    """The menu item does not exist, was deleted, or belongs to another cafe."""
