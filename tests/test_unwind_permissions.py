"""Driver frame closure blocks new game semantics even without terminal state."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

import pytest

from sgs.contracts.choice import ChoiceOption, Options
from sgs.contracts.ids import PlayerId
from sgs.contracts.trace import DecisionRecord
from sgs.effects import (
    CleanupViolationError,
    Driver,
    DriverState,
    Effect,
    StepBudgetExceeded,
    run_outcome,
)
from sgs.rules.domain import RuleContext
from sgs.rules.domain.interpreter import RuleInterpreter, run_rule_program
from tests.helpers import build_runtime

P1, P2 = PlayerId(1), PlayerId(2)
CHOICE = Options("probe", (ChoiceOption("yes", True),))


@dataclass(frozen=True, slots=True)
class CancelProbe(Effect[None]):
    pass


def _runtime():
    runtime, _rules, recorder = build_runtime()
    return runtime, RuleContext.wrap(runtime), recorder


def test_step_budget_cleanup_blocks_mutation_and_new_effect_waits() -> None:
    runtime, ctx, recorder = _runtime()
    finalized: list[str] = []

    async def program() -> None:
        try:
            for _ in range(5):
                await ctx.choose(P2, CHOICE, reason="budget probe")
        finally:
            finalized.append("entered")
            try:
                runtime.change_health(P2, -1, reason="budget finalizer mutation")
            except CleanupViolationError:
                finalized.append("mutation-blocked")
            await ctx.choose(P2, CHOICE, reason="budget finalizer effect")

    with pytest.raises(StepBudgetExceeded):
        run_rule_program(runtime, program(), max_steps=1)

    assert finalized == ["entered", "mutation-blocked"]
    assert runtime.state.players[P2].health == 4
    assert runtime.terminal is None
    assert not [
        record
        for record in recorder.records
        if isinstance(record, DecisionRecord) and record.context == "budget finalizer effect"
    ]


def test_cancellation_cleanup_blocks_mutation_and_preserves_cancellation() -> None:
    runtime, ctx, recorder = _runtime()
    finalized: list[str] = []

    class CancellingInterpreter:
        def __init__(self) -> None:
            self.inner = RuleInterpreter(runtime)

        def interpret(self, effect: Any) -> Any:
            if isinstance(effect, CancelProbe):
                raise asyncio.CancelledError("cancelled")
            return self.inner.interpret(effect)

    async def program() -> None:
        try:
            await CancelProbe()
        finally:
            finalized.append("entered")
            try:
                runtime.change_health(P2, -1, reason="cancel finalizer mutation")
            except CleanupViolationError:
                finalized.append("mutation-blocked")
            await ctx.choose(P2, CHOICE, reason="cancel finalizer effect")

    with pytest.raises(asyncio.CancelledError):
        run_outcome(
            program(),
            CancellingInterpreter(),
            resume_guard=runtime._authority.untrusted_guard,
            unwind_guard=runtime._authority.unwind_guard,
        )

    assert finalized == ["entered", "mutation-blocked"]
    assert runtime.state.players[P2].health == 4
    assert runtime.terminal is None
    assert not [
        record
        for record in recorder.records
        if isinstance(record, DecisionRecord) and record.context == "cancel finalizer effect"
    ]


def test_real_finalizer_error_is_attached_to_original_failure() -> None:
    runtime, ctx, _recorder = _runtime()

    class FinalizerFault(RuntimeError):
        pass

    async def program() -> None:
        try:
            for _ in range(5):
                await ctx.choose(P2, CHOICE, reason="budget probe")
        finally:
            raise FinalizerFault("cleanup failed")

    with pytest.raises(StepBudgetExceeded) as caught:
        run_rule_program(runtime, program(), max_steps=1)
    assert any("FinalizerFault: cleanup failed" in note for note in caught.value.__notes__)
    assert runtime.terminal is None


def test_explicit_driver_close_uses_the_same_unwind_guard() -> None:
    runtime, ctx, _recorder = _runtime()
    blocked: list[str] = []

    async def primed() -> None:
        try:
            await ctx.choose(P2, CHOICE, reason="primed probe")
        finally:
            try:
                runtime.change_health(P2, -1, reason="close finalizer mutation")
            except CleanupViolationError:
                blocked.append("mutation")
            await ctx.choose(P2, CHOICE, reason="close finalizer effect")

    program = primed()
    yielded = program.send(None)
    assert isinstance(yielded, Effect)
    driver = Driver(
        program,
        RuleInterpreter(runtime),
        resume_guard=runtime._authority.untrusted_guard,
        unwind_guard=runtime._authority.unwind_guard,
    )
    driver.close()

    assert driver.state is DriverState.CLOSED
    assert blocked == ["mutation"]
    assert runtime.state.players[P2].health == 4
    assert runtime.terminal is None
