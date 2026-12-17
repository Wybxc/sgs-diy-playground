from __future__ import annotations

from collections.abc import Coroutine
from enum import StrEnum
from typing import Any, Protocol

from .core import Effect
from .errors import (
    DriverStateError,
    InvalidYieldError,
    StepBudgetExceeded,
)


class Handler(Protocol):
    """Answers one effect synchronously.

    A handler may itself drive another program, but that program needs its own
    driver and handler. Handlers must not resume the program that produced the
    current effect.
    """

    def handle(self, effect: Effect[Any]) -> Any: ...


class DriverState(StrEnum):
    READY = "ready"
    RUNNING = "running"
    FINISHED = "finished"
    CLOSED = "closed"


class Driver[R]:
    """Drives one coroutine to completion without an event loop.

    The driver owns its program and resumes it at most once. It never swallows
    an exception raised by the program or its handler; it closes the program
    and lets the original exception propagate.
    """

    def __init__(self, program: Coroutine[Any, Any, R], handler: Handler) -> None:
        self._program = program
        self._handler = handler
        self._state = DriverState.READY
        self._steps = 0

    @property
    def state(self) -> DriverState:
        return self._state

    @property
    def steps(self) -> int:
        return self._steps

    def run(self, *, max_steps: int | None = None) -> R:
        if self._state is not DriverState.READY:
            msg = f"driver cannot run from state {self._state}"
            raise DriverStateError(msg)

        self._state = DriverState.RUNNING
        answer: Any = None
        try:
            while True:
                try:
                    yielded = self._program.send(answer)
                except StopIteration as stop:
                    self._state = DriverState.FINISHED
                    return stop.value

                if not isinstance(yielded, Effect):
                    msg = f"program yielded non-Effect value of type {type(yielded).__name__}"
                    raise InvalidYieldError(msg)

                self._steps += 1
                if max_steps is not None and self._steps > max_steps:
                    msg = f"program exceeded diagnostic step budget of {max_steps}"
                    raise StepBudgetExceeded(msg)

                try:
                    answer = self._handler.handle(yielded)
                except BaseException:
                    self._close_after_failure()
                    raise
        except BaseException:
            if self._state is DriverState.RUNNING:
                self._close_after_failure()
            raise

    def close(self) -> None:
        if self._state is DriverState.RUNNING:
            msg = "cannot close a running driver from outside"
            raise DriverStateError(msg)
        if self._state is DriverState.CLOSED:
            return
        self._program.close()
        self._state = DriverState.CLOSED

    def _close_after_failure(self) -> None:
        self._state = DriverState.CLOSED
        # A generator that already raised is closed; closing again is harmless.
        self._program.close()


def run[R](program: Coroutine[Any, Any, R], handler: Handler, *, max_steps: int | None = None) -> R:
    """Drive ``program`` with ``handler`` until it returns or raises."""

    return Driver(program, handler).run(max_steps=max_steps)
