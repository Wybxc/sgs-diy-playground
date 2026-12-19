from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

import pytest

from sgs.effects import (
    Completed,
    Delegate,
    Driver,
    DriverState,
    DriverStateError,
    Effect,
    Immediate,
    StepBudgetExceeded,
    Stop,
    StopExecution,
    Terminated,
    UnexpectedTerminationError,
    run,
    run_outcome,
)


@dataclass(frozen=True)
class Ping(Effect[int]):
    value: int


@dataclass(frozen=True)
class Finish(Effect[int]):
    value: int


class Inner:
    """Interpret Ping immediately, and Finish as a delegated child program."""

    def __init__(self) -> None:
        self.events: list[str] = []

    def interpret(self, effect: Effect[Any]) -> Immediate[int] | Delegate[int] | Stop[int]:
        if isinstance(effect, Ping):
            self.events.append(f"ping:{effect.value}")
            return Immediate(effect.value * 10)
        if isinstance(effect, Finish):
            self.events.append(f"finish:{effect.value}")

            async def child() -> int:
                self.events.append("child:start")
                first = await Ping(effect.value)
                second = await Ping(first + 1)
                self.events.append("child:end")
                return second

            return Delegate(child())
        raise AssertionError(type(effect))


def test_nested_child_effects_return_to_parent_through_same_driver() -> None:
    handler = Inner()

    async def program() -> int:
        before = await Ping(1)
        nested = await Finish(2)
        after = await Ping(nested)
        return before + after

    assert run(program(), handler) == 2110
    assert handler.events == [
        "ping:1",
        "finish:2",
        "child:start",
        "ping:2",
        "ping:21",
        "child:end",
        "ping:210",
    ]


def test_multilevel_terminal_unwinds_no_parent_and_closes_every_frame() -> None:
    events: list[str] = []

    async def child() -> int:
        try:
            events.append("child:enter")
            await Ping(2)
            return await Finish(99)
        finally:
            events.append("child:close")

    async def middle() -> int:
        try:
            events.append("middle:enter")
            return await child()
        finally:
            events.append("middle:close")
            # This attempted game effect must never be interpreted.
            await Ping(1000)
            events.append("middle:after-forbidden-effect")

    async def outer() -> int:
        try:
            events.append("outer:enter")
            value = await middle()
            events.append("outer:resumed-parent")
            return await Ping(value)
        finally:
            events.append("outer:close")

    class StopOnPing(Inner):
        def interpret(self, effect: Effect[Any]) -> Immediate[int] | Delegate[int] | Stop[int]:
            if isinstance(effect, Ping) and effect.value == 2:
                return Stop(77)
            return super().interpret(effect)

    outcome = run_outcome(outer(), StopOnPing())
    assert outcome == Terminated(77)
    assert events == [
        "outer:enter",
        "middle:enter",
        "child:enter",
        "child:close",
        "middle:close",
        "outer:close",
    ]
    assert "middle:after-forbidden-effect" not in events
    assert "outer:resumed-parent" not in events


def test_nonlocal_stop_signal_closes_from_deep_child_without_swallowing_code() -> None:
    events: list[str] = []

    async def deep() -> None:
        try:
            events.append("deep")
            raise StopExecution("winner")
        finally:
            events.append("deep:close")

    async def parent() -> None:
        try:
            events.append("parent:before")
            await deep()
            events.append("parent:after")
        finally:
            events.append("parent:close")

    outcome = run_outcome(parent(), Inner())
    assert outcome == Terminated("winner")
    assert events == ["parent:before", "deep", "deep:close", "parent:close"]


def test_normal_return_is_not_confused_with_terminal_result() -> None:
    async def program() -> int:
        return await Ping(3)

    assert run_outcome(program(), Inner()) == Completed(30)
    with pytest.raises(UnexpectedTerminationError) as caught:
        run(_terminating(), Inner())
    assert caught.value.outcome == Terminated(5)


async def _terminating() -> int:
    raise StopExecution(5)


def test_step_budget_counts_child_and_parent_effect_requests() -> None:
    events: list[str] = []

    async def program() -> int:
        try:
            return await Finish(2)
        finally:
            events.append("closed")

    with pytest.raises(StepBudgetExceeded):
        run(program(), Inner(), max_steps=2)
    assert events == ["closed"]


def test_finalizer_failure_is_not_reported_as_success() -> None:
    class FailingCleanup(Exception):
        pass

    async def program() -> int:
        try:
            return await Finish(1)
        finally:
            raise FailingCleanup("cleanup failed")

    with pytest.raises(FailingCleanup, match="cleanup failed"):
        run(program(), Inner())


def test_resume_guard_is_active_only_while_child_frame_runs() -> None:
    active: list[bool] = [False]
    observations: list[tuple[str, bool]] = []

    @contextmanager
    def guard() -> Generator[None]:
        active[0] = True
        try:
            yield
        finally:
            active[0] = False

    class Guarded(Inner):
        def interpret(self, effect: Effect[Any]) -> Immediate[int] | Delegate[int] | Stop[int]:
            if isinstance(effect, Finish):
                observations.append(("interpret", active[0]))

                async def child() -> int:
                    observations.append(("child-before", active[0]))
                    value = await Ping(effect.value)
                    observations.append(("child-after", active[0]))
                    return value

                return Delegate(child(), guard)
            if isinstance(effect, Ping):
                observations.append((f"ping:{effect.value}", active[0]))
            return super().interpret(effect)

    async def program() -> int:
        observations.append(("parent-before", active[0]))
        value = await Finish(4)
        observations.append(("parent-after", active[0]))
        return value

    assert run(program(), Guarded()) == 40
    assert all(not flag for label, flag in observations if not label.startswith("child-"))
    assert ("child-before", True) in observations
    assert ("child-after", True) in observations
    assert active[0] is False


def test_terminal_state_and_reentry_are_rejected() -> None:
    driver = Driver(_terminating(), Inner())
    assert driver.run_outcome() == Terminated(5)
    assert driver.state is DriverState.TERMINATED
    with pytest.raises(DriverStateError):
        driver.run_outcome()
    driver.close()
    assert driver.state is DriverState.TERMINATED


def test_terminal_suppresses_forbidden_effect_inside_finally() -> None:
    class EndlessFinally(Inner):
        def interpret(self, effect: Effect[Any]) -> Immediate[int] | Delegate[int] | Stop[int]:
            if isinstance(effect, Finish):
                return Stop(1)
            return super().interpret(effect)

    seen: list[int] = []

    class RecordingFinally(EndlessFinally):
        def interpret(self, effect: Effect[Any]) -> Immediate[int] | Delegate[int] | Stop[int]:
            if isinstance(effect, Ping):
                seen.append(effect.value)
            return super().interpret(effect)

    async def program() -> int:
        try:
            return await Finish(1)
        finally:
            while True:
                await Ping(1)

    assert run_outcome(program(), RecordingFinally()) == Terminated(1)
    assert seen == []


def test_finalizer_raising_real_error_is_not_swallowed_by_terminal() -> None:
    class CleanupFailure(RuntimeError):
        pass

    async def program() -> int:
        try:
            raise StopExecution(9)
        finally:
            raise CleanupFailure("real cleanup fault")

    with pytest.raises(CleanupFailure, match="real cleanup fault"):
        run_outcome(program(), Inner())
