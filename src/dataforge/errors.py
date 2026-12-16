"""Errors raised by DataForge code. Each one marks a situation the caller may want to handle."""


class DataForgeError(Exception):
    """Base for every DataForge error, so callers can catch all of them in one place."""


class DatabaseNotEmptyError(DataForgeError):
    """fill-db only loads into an empty database: history can't be merged into existing data."""
