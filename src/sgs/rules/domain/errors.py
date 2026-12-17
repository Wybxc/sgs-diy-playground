"""Errors raised when a domain operation violates the active rule contract."""


class RuleViolation(Exception):
    """A domain operation was asked to do something illegal in the current state."""


class InvocationClosedError(RuleViolation):
    """A retained skill context was used after its invocation scope ended."""
