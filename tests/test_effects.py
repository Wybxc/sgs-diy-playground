from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest

from sgs.effects import (
    Driver,
    DriverState,
    DriverStateError,
    Effect,
    InvalidYieldError,
    StepBudgetExceeded,
    UnhandledEffectError,
    run,
)


@dataclass(frozen=True)
class Ping(Effect[int]):
    value: int


@dataclass(frozen=True)
class Other(Effect[int]):
    pass


class PingHandler:
    def __init__(self) -> None:
        self.seen: list[int] = []

    def handle(self, effect: Effect[Any]) -> int:
        if not isinstance(effect, Ping):
            raise UnhandledEffectError(type(effect).__name__)
        self.seen.append(effect.value)
        return effect.value * 10


def test_await_effect_yields_itself_and_receives_answer() -> None:
    seen: list[object] = []

    async def program() -> int:
        first = await Ping(2)
        second = await Ping(first + 1)
        return second

    coroutine = program()
    effect = coroutine.send(None)
    assert effect == Ping(2)
    seen.append(effect)
    effect = coroutine.send(20)
    assert effect == Ping(21)
    seen.append(effect)
    with pytest.raises(StopIteration) as stopped:
        coroutine.send(210)
    assert stopped.value.value == 210
    assert seen == [Ping(2), Ping(21)]


def test_driver_runs_composed_async_functions_without_event_loop() -> None:
    handler = PingHandler()

    async def inner(value: int) -> int:
        return await Ping(value) + 1

    async def program() -> int:
        return await inner(3) + await Ping(4)

    assert run(program(), handler) == 71
    assert handler.seen == [3, 4]


def test_non_effect_yield_is_a_protocol_error_and_closes_program() -> None:
    finalized = False

    class YieldsInt:
        def __await__(self) -> Any:
            yield 3

    async def program() -> None:
        nonlocal finalized
        try:
            await YieldsInt()
        finally:
            finalized = True

    with pytest.raises(InvalidYieldError):
        run(program(), PingHandler())
    assert finalized


def test_handler_exception_is_original_exception_and_program_closes() -> None:
    finalized = False

    class Boom(Exception):
        pass

    class Failing:
        def handle(self, effect: Effect[Any]) -> Any:
            raise Boom

    async def program() -> None:
        nonlocal finalized
        try:
            await Ping(1)
        finally:
            finalized = True

    with pytest.raises(Boom):
        run(program(), Failing())
    assert finalized


def test_program_exception_is_not_swallowed_or_turned_into_an_answer() -> None:
    class ProgramBoom(Exception):
        pass

    async def program() -> None:
        await Ping(1)
        raise ProgramBoom

    handler = PingHandler()
    with pytest.raises(ProgramBoom):
        run(program(), handler)
    assert handler.seen == [1]


def test_unknown_effect_is_not_forwarded_as_a_value() -> None:
    async def program() -> int:
        return await Other()

    with pytest.raises(UnhandledEffectError):
        run(program(), PingHandler())


def test_step_budget_is_diagnostic_and_closes_the_program() -> None:
    finalized = False

    async def program() -> None:
        nonlocal finalized
        try:
            while True:
                await Ping(1)
        finally:
            finalized = True

    with pytest.raises(StepBudgetExceeded):
        run(program(), PingHandler(), max_steps=3)
    assert finalized


def test_driver_lifecycle_rejects_second_run_and_close_is_idempotent() -> None:
    driver = Driver(PingHandlerDriven(), PingHandler())
    assert driver.run() == 10
    assert driver.state is DriverState.FINISHED
    with pytest.raises(DriverStateError):
        driver.run()
    driver.close()
    driver.close()
    assert driver.state is DriverState.CLOSED


async def PingHandlerDriven() -> int:
    return await Ping(1)


def test_handler_cannot_resume_the_program_that_is_running() -> None:
    holder: list[Driver[int]] = []

    class Reentrant:
        def handle(self, effect: Effect[Any]) -> int:
            del effect
            return holder[0].run()

    async def program() -> int:
        return await Ping(1)

    driver = Driver(program(), Reentrant())
    holder.append(driver)
    with pytest.raises(DriverStateError):
        driver.run()
    assert driver.state is DriverState.CLOSED


def test_nested_programs_have_independent_drivers_and_handlers() -> None:
    outer_seen: list[int] = []
    inner_seen: list[int] = []

    class Outer:
        def handle(self, effect: Effect[Any]) -> int:
            assert isinstance(effect, Ping)
            outer_seen.append(effect.value)
            inner_handler = PingHandler()
            answer = run(inner_program(), inner_handler)
            inner_seen.extend(inner_handler.seen)
            return answer

    async def inner_program() -> int:
        return await Ping(5) + await Ping(6)

    async def outer_program() -> int:
        return await Ping(1) + 1

    assert run(outer_program(), Outer()) == 111
    assert outer_seen == [1]
    assert inner_seen == [5, 6]
