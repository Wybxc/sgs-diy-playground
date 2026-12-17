"""Errors raised when a domain operation violates the active rule contract."""


class RuleViolation(Exception):
    """A domain operation was asked to do something illegal in the current state."""
