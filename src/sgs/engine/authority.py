"""Execution authority around one game's mutable kernel.

The authority separates three states that otherwise blur together:

- direct synchronous mutation from trusted interpreter/domain frames;
- public rule programs and callbacks, which may request effects but cannot
  call kernel mutators directly while a driver is running;
- normal terminal closure, which rejects further mutation and carries an
  absorbing control result back through the one-shot driver.

Outside a running driver, explicit test/fixture setup may still call the setup
mutators directly. This is a trusted-code boundary, not a Python sandbox.
"""

from __future__ import annotations

import sys
from collections.abc import Generator
from contextlib import contextmanager
from typing import NoReturn

from sgs.effects import (
    CleanupViolationError,
    ExecutionClosedError,
    StopExecution,
    trusted_rule_resume,
    untrusted_rule_resume,
)

_NO_TERMINAL = object()


class UnmediatedMutationError(RuntimeError):
    """A rule program attempted to mutate kernel state without an Effect."""


class RuntimeAuthority:
    __slots__ = ("_active_depth", "_terminal", "_trusted_depth", "_unwinding_depth")

    def __init__(self) -> None:
        self._active_depth = 0
        self._trusted_depth = 0
        self._unwinding_depth = 0
        self._terminal: object = _NO_TERMINAL

    @property
    def terminal(self) -> object | None:
        return None if self._terminal is _NO_TERMINAL else self._terminal

    @property
    def closed(self) -> bool:
        return self._terminal is not _NO_TERMINAL

    @contextmanager
    def trusted_guard(self) -> Generator[None]:
        self._active_depth += 1
        self._trusted_depth += 1
        try:
            with trusted_rule_resume():
                yield
        finally:
            self._trusted_depth -= 1
            self._active_depth -= 1

    @contextmanager
    def untrusted_guard(self) -> Generator[None]:
        saved_trusted = self._trusted_depth
        self._active_depth += 1
        self._trusted_depth = 0
        try:
            with untrusted_rule_resume():
                yield
        finally:
            self._trusted_depth = saved_trusted
            self._active_depth -= 1

    @contextmanager
    def unwind_guard(self) -> Generator[None]:
        """Forbid new game semantics while driver frames are being closed."""

        self._unwinding_depth += 1
        try:
            yield
        finally:
            self._unwinding_depth -= 1

    def ensure_not_terminal(self) -> None:
        if self._unwinding_depth > 0:
            msg = "game state mutation attempted while execution frames are unwinding"
            raise CleanupViolationError(msg)
        if self._terminal is not _NO_TERMINAL:
            raise ExecutionClosedError("game execution is already terminated")

    def require_mutation(self, operation: str) -> None:
        if self._unwinding_depth > 0:
            msg = (
                f"{operation} attempted during frame cleanup; finalizers cannot start "
                "new game operations"
            )
            raise CleanupViolationError(msg)
        if self._terminal is not _NO_TERMINAL:
            raise ExecutionClosedError("game execution is already terminated")
        if self._active_depth > 0 and self._trusted_depth == 0:
            msg = (
                f"{operation} attempted direct kernel mutation from an untrusted "
                "rule frame; request a typed Effect instead"
            )
            active_exception = sys.exception()
            if active_exception is not None:
                active_exception.add_note(f"{msg}; cannot start new game semantics while unwinding")
                raise active_exception
            raise UnmediatedMutationError(msg)

    def terminate(self, outcome: object) -> NoReturn:
        if self._terminal is not _NO_TERMINAL:
            raise StopExecution(self._terminal)
        self._terminal = outcome
        raise StopExecution(outcome)


__all__ = ["RuntimeAuthority", "UnmediatedMutationError"]
