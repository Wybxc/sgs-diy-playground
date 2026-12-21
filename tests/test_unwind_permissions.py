"""Driver frame closure blocks new game semantics even without terminal state."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

import pytest

from sgs.contracts.choice import ChoiceOption, Options
from sgs.contracts.ids import CapabilityGrantId, PlayerId, SkillId
from sgs.contracts.trace import DecisionRecord, InvocationRecord
from sgs.effects import (
    CleanupViolationError,
    Delegate,
    Driver,
    DriverState,
    Effect,
    StepBudgetExceeded,
    run_outcome,
)
from sgs.rules.authoring import BoundPlayer, General, Skill
from sgs.rules.domain import RuleContext
from sgs.rules.domain.interpreter import RuleInterpreter, run_rule_program
from sgs.rules.domain.ruleeffects import (
    NumericRuleModifier,
    rule_effect_ledger,
)
from sgs.rules.sdk import ContentRegistry, ExtensionPackage
from tests.helpers import build_runtime, drive

P1, P2 = PlayerId(1), PlayerId(2)
CHOICE = Options("probe", (ChoiceOption("yes", True),))
WINDOW = "test.unwind-permissions/window"
FAILURE_SKILL = SkillId("test.unwind-permissions.failure")


@dataclass(frozen=True, slots=True)
class CancelProbe(Effect[None]):
    pass


@dataclass(frozen=True, slots=True)
class TrustedCleanupProbe(Effect[None]):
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


class _Bystander(General):
    id = "test.unwind-permissions.bystander"
    name = "cleanup-bystander"
    faction = "test"
    max_health = 4


def _failure_runtime(general: type[General]) -> tuple[Any, Any]:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.unwind-permissions",
            version="1",
            generals=(general, _Bystander),
        ),
        digest="b" * 64,
    )
    runtime, _rules, recorder = build_runtime(
        generals=("failure-probe", "cleanup-bystander"),
        bundle=registry.resolve(),
    )
    return runtime, recorder


def test_untrusted_handler_finally_cannot_await_effect_after_failure() -> None:
    class FailureInFinally(General):
        id = "test.unwind-permissions.failure_probe"
        name = "failure-probe"
        faction = "test"
        max_health = 4

        probe = Skill("失败清理探针", id=FAILURE_SKILL)

        @probe.trigger(WINDOW)
        async def fail(self: BoundPlayer, event: Any) -> None:
            del event
            await self.commit_skill()
            try:
                raise LookupError("original handler failure")
            finally:
                await self.draw(1)

    runtime, recorder = _failure_runtime(FailureInFinally)

    with pytest.raises(LookupError, match="original handler failure") as caught:
        drive(
            runtime,
            runtime.dispatch(WINDOW, actor=P1, targets=(P1,), summary="failure probe"),
        )

    assert any(
        "cleanup may not start new game semantics" in note
        for note in getattr(caught.value, "__notes__", ())
    )
    assert runtime.state.hand(P1) == ()
    assert runtime.terminal is None
    assert [
        record.status
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == FAILURE_SKILL
    ] == ["opportunity", "started", "committed", "failed"]


def test_untrusted_finally_direct_mutation_preserves_original_failure() -> None:
    class DirectMutationInFinally(General):
        id = "test.unwind-permissions.direct_mutation_probe"
        name = "failure-probe"
        faction = "test"
        max_health = 4

        probe = Skill("失败直写探针", id=FAILURE_SKILL)

        @probe.trigger(WINDOW)
        async def fail(self: BoundPlayer, event: Any) -> None:
            del event
            await self.commit_skill()
            try:
                raise LookupError("original direct mutation failure")
            finally:
                runtime.change_health(P2, -1, reason="forbidden finalizer mutation")

    runtime, _recorder = _failure_runtime(DirectMutationInFinally)

    with pytest.raises(LookupError, match="original direct mutation failure") as caught:
        drive(
            runtime,
            runtime.dispatch(WINDOW, actor=P1, targets=(P1,), summary="mutation probe"),
        )

    assert any(
        "cannot start new game semantics while unwinding" in note
        for note in getattr(caught.value, "__notes__", ())
    )
    assert runtime.state.players[P2].health == 4
    assert runtime.terminal is None


def test_handler_may_act_after_catching_and_leaving_the_except_block() -> None:
    class LeakNothing(General):
        id = "test.unwind-permissions.recovery_probe"
        name = "failure-probe"
        faction = "test"
        max_health = 4

        probe = Skill("正常捕获后继续", id=FAILURE_SKILL)

        @probe.trigger(WINDOW)
        async def recover(self: BoundPlayer, event: Any) -> None:
            del event
            recovered = False
            try:
                raise LookupError("handled condition")
            except LookupError:
                recovered = True
            assert recovered
            await self.commit_skill()
            await self.draw(1)

    runtime, _recorder = _failure_runtime(LeakNothing)

    drive(
        runtime,
        runtime.dispatch(WINDOW, actor=P1, targets=(P1,), summary="recovery probe"),
    )

    assert len(runtime.state.hand(P1)) == 1
    assert runtime.terminal is None


def test_trusted_rule_frame_can_rollback_ledger_effect_during_unwind() -> None:
    runtime, ctx, _recorder = _runtime()
    effect = rule_effect_ledger(runtime).apply(
        source=CapabilityGrantId("skill:test.unwind-permissions#instance:1@invocation:1"),
        subject=P1,
        modifier=NumericRuleModifier(
            key="draw_count",
            layer=0,
            priority=0,
            op="add",
            value=1,
            reason="trusted rollback probe",
        ),
    )
    assert rule_effect_ledger(runtime).is_active(effect)

    async def cleanup_program() -> None:
        try:
            raise LookupError("trusted outer failure")
        except LookupError:
            await ctx.revoke_rule_effect(effect)

    class CleanupInterpreter:
        def __init__(self) -> None:
            self.inner = RuleInterpreter(runtime)

        def interpret(self, effect: Any) -> Any:
            if isinstance(effect, TrustedCleanupProbe):
                return Delegate(
                    cleanup_program(),
                    runtime._authority.trusted_guard,
                    runtime._authority.unwind_guard,
                )
            return self.inner.interpret(effect)

    outcome = run_outcome(
        _await_trusted_cleanup(),
        CleanupInterpreter(),
        resume_guard=runtime._authority.untrusted_guard,
        unwind_guard=runtime._authority.unwind_guard,
    )
    assert outcome.value is None
    assert not rule_effect_ledger(runtime).is_active(effect)
    assert runtime.state.invariant_violations() == []


async def _await_trusted_cleanup() -> None:
    await TrustedCleanupProbe()
