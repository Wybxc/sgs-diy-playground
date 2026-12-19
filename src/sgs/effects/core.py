from __future__ import annotations

from collections.abc import Callable, Coroutine, Generator
from contextlib import AbstractContextManager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from .errors import CleanupViolationError

_closing_frames: ContextVar[int] = ContextVar("sgs_closing_effect_frames", default=0)


@contextmanager
def frame_cleanup_context() -> Generator[None]:
    """Mark that a driver is closing coroutine frames, not resuming them."""

    token = _closing_frames.set(_closing_frames.get() + 1)
    try:
        yield
    finally:
        _closing_frames.reset(token)


class Effect[T]:
    """A one-shot request yielded by a program driven by this package.

    Awaiting an Effect yields the effect object itself. The driver decides how
    to answer it and sends the answer back into the suspended coroutine.
    """

    __slots__ = ()

    def __await__(self) -> Generator[Effect[T], T, T]:
        if _closing_frames.get() > 0:
            msg = "cannot await an Effect while its driver frame is being closed"
            raise CleanupViolationError(msg)
        answer = yield self
        return answer


@dataclass(frozen=True, slots=True)
class Immediate[T]:
    """An interpreter finished one effect without delegating to a child frame."""

    value: T


type ResumeGuard = Callable[[], AbstractContextManager[None]]


@dataclass(frozen=True, slots=True)
class Delegate[T]:
    """An interpreter asks the same driver to run a child program.

    The child is a one-shot coroutine owned by the driver until it finishes.
    An optional resume guard is entered only while the driver is actually
    resuming that frame, never while another frame or the caller runs.
    """

    program: Coroutine[Any, Any, T]
    resume_guard: ResumeGuard | None = None
    unwind_guard: ResumeGuard | None = None


@dataclass(frozen=True, slots=True)
class Stop[T]:
    """The current game reached a normal terminal outcome.

    This is an absorbing interpreter result: the driver closes every remaining
    frame and never resumes a parent program or interprets another effect.
    """

    value: T


class StopExecution[T](BaseException):
    """Internal non-local signal carrying one absorbing terminal result.

    It intentionally derives from ``BaseException`` rather than ``Exception``
    so ordinary rule error handlers do not turn termination into a failure.
    Domain code must raise it only from an interpreter-owned mutation boundary.
    """

    def __init__(self, value: T) -> None:
        self.value = value
        super().__init__("game execution reached a normal terminal outcome")


@dataclass(frozen=True, slots=True)
class Completed[T]:
    """A driven program returned normally."""

    value: T


@dataclass(frozen=True, slots=True)
class Terminated[T]:
    """A driven program stopped through the absorbing terminal control path."""

    value: T
