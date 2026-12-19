from __future__ import annotations

from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol, cast

from .core import (
    Completed,
    Delegate,
    Effect,
    Immediate,
    ResumeGuard,
    Stop,
    StopExecution,
    Terminated,
    frame_cleanup_context,
)
from .errors import (
    CleanupViolationError,
    DriverStateError,
    ExecutionClosedError,
    InvalidYieldError,
    StepBudgetExceeded,
    UnexpectedTerminationError,
)


class Handler(Protocol):
    """Answers one effect synchronously.

    A handler may itself drive another program, but that program needs its own
    driver and handler. Handlers must not resume the program that produced the
    current effect.
    """

    def handle(self, effect: Effect[Any]) -> Any: ...


class Interpreter(Protocol):
    """Answers effects with explicit immediate, child-frame, or stop results."""

    def interpret(self, effect: Effect[Any]) -> Immediate[Any] | Delegate[Any] | Stop[Any]: ...


type EffectInterpreter = Handler | Interpreter


class DriverState(StrEnum):
    READY = "ready"
    RUNNING = "running"
    FINISHED = "finished"
    TERMINATED = "terminated"
    CLOSED = "closed"


@dataclass(slots=True)
class _Frame:
    program: Coroutine[Any, Any, Any]
    resume_guard: ResumeGuard | None = None
    unwind_guard: ResumeGuard | None = None


class Driver[R]:
    """Drives one coroutine to completion without an event loop.

    All parent and child programs run on one frame stack. The driver resumes
    only the top frame; a delegated child returns its value to the awaiting
    parent, while a terminal outcome closes the entire stack without resuming
    any parent. It never swallows an exception raised by a program or its
    interpreter, and never guesses whether an arbitrary return value is a
    coroutine: child delegation is the explicit :class:`Delegate` result.
    """

    def __init__(
        self,
        program: Coroutine[Any, Any, R],
        handler: EffectInterpreter,
        *,
        resume_guard: ResumeGuard | None = None,
        unwind_guard: ResumeGuard | None = None,
        terminal_probe: Callable[[], object | None] | None = None,
    ) -> None:
        self._frames: list[_Frame] = [_Frame(program, resume_guard, unwind_guard)]
        self._handler = handler
        self._terminal_probe = terminal_probe
        self._initial_terminal = None if terminal_probe is None else terminal_probe()
        self._state = DriverState.READY
        self._steps = 0

    @property
    def state(self) -> DriverState:
        return self._state

    @property
    def steps(self) -> int:
        return self._steps

    def run(self, *, max_steps: int | None = None) -> R:
        outcome = self.run_outcome(max_steps=max_steps)
        if isinstance(outcome, Completed):
            return outcome.value
        raise UnexpectedTerminationError(outcome)

    def run_outcome(self, *, max_steps: int | None = None) -> Completed[R] | Terminated[Any]:
        """Run until normal completion or one absorbing terminal outcome."""

        if self._state is not DriverState.READY:
            msg = f"driver cannot run from state {self._state}"
            raise DriverStateError(msg)

        self._state = DriverState.RUNNING
        answer: Any = None
        pending_error: BaseException | None = None
        try:
            while True:
                frame = self._frames[-1]
                try:
                    if pending_error is None:
                        yielded = self._resume(frame, answer)
                    else:
                        error = pending_error
                        pending_error = None
                        yielded = self._resume_throw(frame, error)
                except StopIteration as stop:
                    self._frames.pop()
                    terminal = self._probe_terminal()
                    if terminal is not None:
                        return self._terminated(terminal)
                    if self._frames:
                        answer = stop.value
                        continue
                    self._state = DriverState.FINISHED
                    return Completed(stop.value)
                except StopExecution as terminal:
                    return self._terminated(terminal.value)
                except Exception as error:
                    # Match Python await semantics: an ordinary exception is
                    # thrown into the awaiting parent, which may recover it.
                    terminal = self._probe_terminal()
                    if terminal is not None:
                        return self._terminated(terminal)
                    self._frames.pop()
                    if not self._frames:
                        self._state = DriverState.CLOSED
                        raise error
                    pending_error = error
                    answer = None
                    continue
                except BaseException as error:
                    self._state = DriverState.CLOSED
                    self._close_frames_after_failure(error)
                    raise

                terminal = self._probe_terminal()
                if terminal is not None:
                    return self._terminated(terminal)
                if not isinstance(yielded, Effect):
                    msg = f"program yielded non-Effect value of type {type(yielded).__name__}"
                    raise InvalidYieldError(msg)

                self._steps += 1
                if max_steps is not None and self._steps > max_steps:
                    msg = f"program exceeded diagnostic step budget of {max_steps}"
                    raise StepBudgetExceeded(msg)

                try:
                    result = self._interpret(yielded)
                except StopExecution as terminal:
                    return self._terminated(terminal.value)
                except Exception as error:
                    # A handler failure is an exception from awaiting the
                    # yielded Effect; throw it into that same frame.
                    pending_error = error
                    answer = None
                    continue
                except BaseException as error:
                    self._state = DriverState.CLOSED
                    self._close_frames_after_failure(error)
                    raise

                if isinstance(result, Delegate):
                    self._frames.append(
                        _Frame(result.program, result.resume_guard, result.unwind_guard)
                    )
                    answer = None
                elif isinstance(result, Stop):
                    return self._terminated(result.value)
                elif isinstance(result, Immediate):
                    answer = result.value
                else:  # pragma: no cover - protocol guard
                    msg = f"interpreter returned invalid result {type(result).__name__}"
                    raise TypeError(msg)
        except BaseException as error:
            if self._state in {DriverState.RUNNING, DriverState.TERMINATED}:
                self._state = DriverState.CLOSED
                self._close_frames_after_failure(error)
            raise

    def _resume(self, frame: _Frame, answer: Any) -> Any:
        if frame.resume_guard is None:
            return frame.program.send(answer)
        with frame.resume_guard():
            return frame.program.send(answer)

    def _resume_throw(self, frame: _Frame, error: BaseException) -> Any:
        if frame.resume_guard is None:
            return frame.program.throw(error)
        with frame.resume_guard():
            return frame.program.throw(error)

    def _interpret(self, effect: Effect[Any]) -> Immediate[Any] | Delegate[Any] | Stop[Any]:
        interpret = getattr(self._handler, "interpret", None)
        if callable(interpret):
            result = interpret(effect)
            if not isinstance(result, (Immediate, Delegate, Stop)):
                msg = f"interpreter returned invalid result {type(result).__name__}"
                raise TypeError(msg)
            return result
        if not hasattr(self._handler, "handle"):
            msg = f"effect handler {type(self._handler).__name__} has neither interpret nor handle"
            raise TypeError(msg)
        handle = cast("Handler", self._handler).handle
        return Immediate(handle(effect))

    def _probe_terminal(self) -> object | None:
        if self._terminal_probe is None or self._initial_terminal is not None:
            return None
        return self._terminal_probe()

    def _terminated[S](self, value: S) -> Terminated[S]:
        self._state = DriverState.TERMINATED
        self._close_frames_after_terminal()
        return Terminated(value)

    def close(self) -> None:
        if self._state is DriverState.RUNNING:
            msg = "cannot close a running driver from outside"
            raise DriverStateError(msg)
        if self._state in {DriverState.CLOSED, DriverState.TERMINATED}:
            return
        if self._state is DriverState.READY:
            self._close_frame(self._frames[0])
            self._frames.clear()
        else:
            self._close_frames_after_terminal()
        self._state = DriverState.CLOSED

    def _close_frames_after_failure(self, original: BaseException) -> None:
        """Close every frame while preserving the original failure.

        A finalizer error is attached as a note instead of replacing the
        exception that actually ended execution.
        """

        for frame in reversed(self._frames):
            try:
                self._close_frame(frame)
            except BaseException as finalizer:
                detail = f"{type(finalizer).__name__}: {finalizer}"
                original.add_note(f"frame finalizer also failed: {detail}")
        self._frames.clear()

    def _close_frames_after_terminal(self) -> None:
        """Close all suspended frames without allowing new game semantics."""

        frames = list(reversed(self._frames))
        self._frames.clear()
        failure: BaseException | None = None
        for frame in frames:
            try:
                self._close_frame(frame)
            except BaseException as error:
                if failure is None:
                    failure = error
                else:
                    failure.add_note(
                        f"another frame finalizer failed: {type(error).__name__}: {error}"
                    )
        if failure is not None:
            raise failure

    @staticmethod
    def _close_frame(frame: _Frame) -> None:
        """Close one frame in explicit cleanup mode.

        ``Effect.__await__`` refuses new awaits while the cleanup context is
        active, and the frame's unwind guard denies kernel mutations. Structural
        cleanup, record closure and resource release remain available. Forbidden
        cleanup activity is absorbed here; real finalizer exceptions propagate.
        """

        try:
            with frame_cleanup_context():
                if frame.unwind_guard is None:
                    frame.program.close()
                else:
                    with frame.unwind_guard():
                        frame.program.close()
        except (CleanupViolationError, ExecutionClosedError, StopExecution):
            return


def run[R](
    program: Coroutine[Any, Any, R],
    handler: EffectInterpreter,
    *,
    max_steps: int | None = None,
    resume_guard: ResumeGuard | None = None,
    unwind_guard: ResumeGuard | None = None,
    terminal_probe: Callable[[], object | None] | None = None,
) -> R:
    """Drive ``program`` with ``handler`` until it returns or raises."""

    return Driver(
        program,
        handler,
        resume_guard=resume_guard,
        unwind_guard=unwind_guard,
        terminal_probe=terminal_probe,
    ).run(max_steps=max_steps)


def run_outcome[R](
    program: Coroutine[Any, Any, R],
    handler: EffectInterpreter,
    *,
    max_steps: int | None = None,
    resume_guard: ResumeGuard | None = None,
    unwind_guard: ResumeGuard | None = None,
    terminal_probe: Callable[[], object | None] | None = None,
) -> Completed[R] | Terminated[Any]:
    """Drive a program and retain a normal terminal outcome as data."""

    return Driver(
        program,
        handler,
        resume_guard=resume_guard,
        unwind_guard=unwind_guard,
        terminal_probe=terminal_probe,
    ).run_outcome(max_steps=max_steps)
