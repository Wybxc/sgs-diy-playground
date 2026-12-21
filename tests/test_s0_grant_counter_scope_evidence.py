"""Independent conformance evidence for same-named grant instance counters."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from sgs.contracts.ids import PlayerId, SkillId
from sgs.rules.authoring import BoundPlayer, General, OncePerTurn, Skill
from sgs.rules.sdk import (
    ONCE_PER_TURN_COUNTER,
    ContentBundle,
    ContentRegistry,
    ExtensionPackage,
)
from tests.helpers import build_runtime, drive

P1, P2 = PlayerId(1), PlayerId(2)
SKILL = SkillId("test.s0-grant-counter-evidence/repeat")
TIMING = "test.s0-grant-counter-evidence/window"
_CALLS: list[tuple[PlayerId, int]] = []


def _bundle() -> ContentBundle:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-grant-counter-evidence",
            version="1",
            generals=(_Repeater, _Bystander),
        ),
        digest="7" * 64,
    )
    return registry.resolve()


class _Repeater(General):
    id = "test.s0-grant-counter-evidence.repeater"
    name = "s0-counter-repeater"
    faction = "test"
    max_health = 4

    repeat = Skill("同名复响", id=SKILL)

    @repeat.trigger(TIMING, limit=OncePerTurn())
    async def on_window(self: BoundPlayer, event: Any) -> None:
        del event
        await self.commit_skill()
        await self.set_counter("ticks", self.counter("ticks") + 1)
        _CALLS.append((self.id, self.instance))


class _Bystander(General):
    id = "test.s0-grant-counter-evidence.bystander"
    name = "s0-counter-bystander"
    faction = "test"
    max_health = 4


@dataclass(frozen=True, slots=True)
class GrantScopeObservation:
    first_instance: int
    second_instance: int
    regranted_instance: int
    first_window: tuple[int, ...]
    repeated_same_turn_window: tuple[int, ...]
    revoked_instance: int
    active_after_revoke: tuple[int, ...]
    after_revoke_window: tuple[int, ...]
    revoked_counter_removed: bool
    surviving_counter_preserved: bool
    active_after_regrant: tuple[int, ...]
    after_regrant_window: tuple[int, ...]
    second_counter_after_regrant_window: int
    next_turn_window: tuple[int, ...]
    active_after_next_turn_window: tuple[int, ...]
    active_ticks_after_next_turn_window: tuple[tuple[int, int], ...]
    surviving_ticks_after_next_turn_window: int


def _scope_violations(observation: GrantScopeObservation) -> set[str]:
    """Check sn=110 same-named skill independence and per-instance counters."""

    violations: set[str] = set()
    first = observation.first_instance
    second = observation.second_instance
    regranted = observation.regranted_instance
    if not (0 < first < second < regranted):
        violations.add("G1")
    if observation.first_window != (first, second):
        violations.add("G1")
    if observation.repeated_same_turn_window:
        violations.add("G2")
    if observation.revoked_instance != first or observation.active_after_revoke != (second,):
        violations.add("G3")
    if observation.after_revoke_window:
        violations.add("G3")
    if not observation.revoked_counter_removed:
        violations.add("G3")
    if not observation.surviving_counter_preserved:
        violations.add("G3")
    if regranted in {first, second}:
        violations.add("G4")
    if observation.active_after_regrant != (second, regranted):
        violations.add("G4")
    if observation.after_regrant_window != (regranted,):
        violations.add("G4")
    if observation.second_counter_after_regrant_window != 1:
        violations.add("G2")
    if observation.next_turn_window != (second, regranted):
        violations.add("G5")
    if observation.active_after_next_turn_window != (second, regranted):
        violations.add("G5")
    if observation.active_ticks_after_next_turn_window != ((second, 2), (regranted, 2)):
        violations.add("G5")
    if observation.surviving_ticks_after_next_turn_window != 2:
        violations.add("G5")
    return violations


def _production_observation() -> GrantScopeObservation:
    _CALLS.clear()
    runtime, _rules, _recorder = build_runtime(
        generals=("s0-counter-bystander", "s0-counter-bystander"),
        bundle=_bundle(),
    )
    runtime.set_phase_context(1, P2, "play")

    def grant() -> int:
        value = drive(runtime, runtime.grant_skill_effect(P2, SKILL))
        assert isinstance(value, int)
        return value

    def window() -> tuple[int, ...]:
        _CALLS.clear()
        drive(
            runtime,
            runtime.dispatch(
                TIMING,
                actor=P2,
                targets=(),
                summary="grant-counter evidence window",
            ),
        )
        return tuple(instance for player, instance in _CALLS if player == P2)

    def active_instances() -> tuple[int, ...]:
        return tuple(
            grant.instance for grant in runtime.state.players[P2].skills if grant.skill == SKILL
        )

    def active_ticks() -> tuple[tuple[int, int], ...]:
        return tuple(
            (instance, runtime.counter(P2, instance, "ticks")) for instance in active_instances()
        )

    first_instance = grant()
    second_instance = grant()
    first_window = window()
    repeated_same_turn_window = window()

    revoked_instance = first_instance
    drive(
        runtime,
        runtime.revoke_skill_effect(
            P2,
            revoked_instance,
            reason="证据：只撤销一个同名触发授予",
        ),
    )
    active_after_revoke = active_instances()
    after_revoke_window = window()
    revoked_counter_removed = (
        all(
            (P2, first_instance, name) not in runtime.state.counters
            for name in (ONCE_PER_TURN_COUNTER, "ticks")
        )
        and (P2, first_instance, ONCE_PER_TURN_COUNTER) not in runtime.state.usage_scopes
    )
    surviving_counter_preserved = (
        runtime.counter(P2, second_instance, ONCE_PER_TURN_COUNTER) == 1
        and runtime.counter(P2, second_instance, "ticks") == 1
        and runtime.state.usage_scopes.get((P2, second_instance, ONCE_PER_TURN_COUNTER))
        == ("turn", 1)
    )

    regranted_instance = grant()
    active_after_regrant = active_instances()
    after_regrant_window = window()
    second_counter_after_regrant_window = runtime.counter(
        P2,
        second_instance,
        ONCE_PER_TURN_COUNTER,
    )

    runtime.set_phase_context(2, P1, "play")
    next_turn_window = window()
    active_after_next_turn_window = active_instances()
    active_ticks_after_next_turn_window = active_ticks()
    surviving_ticks_after_next_turn_window = runtime.counter(P2, second_instance, "ticks")
    assert runtime.state.invariant_violations() == []
    return GrantScopeObservation(
        first_instance=first_instance,
        second_instance=second_instance,
        regranted_instance=regranted_instance,
        first_window=first_window,
        repeated_same_turn_window=repeated_same_turn_window,
        revoked_instance=revoked_instance,
        active_after_revoke=active_after_revoke,
        after_revoke_window=after_revoke_window,
        revoked_counter_removed=revoked_counter_removed,
        surviving_counter_preserved=surviving_counter_preserved,
        active_after_regrant=active_after_regrant,
        after_regrant_window=after_regrant_window,
        second_counter_after_regrant_window=second_counter_after_regrant_window,
        next_turn_window=next_turn_window,
        active_after_next_turn_window=active_after_next_turn_window,
        active_ticks_after_next_turn_window=active_ticks_after_next_turn_window,
        surviving_ticks_after_next_turn_window=surviving_ticks_after_next_turn_window,
    )


def test_production_same_named_grant_instances_isolate_limits_and_revocation() -> None:
    observation = _production_observation()

    assert _scope_violations(observation) == set()
    assert observation.first_window == (
        observation.first_instance,
        observation.second_instance,
    )
    assert observation.repeated_same_turn_window == ()
    assert observation.active_after_revoke == (observation.second_instance,)
    assert observation.after_regrant_window == (observation.regranted_instance,)
    assert observation.second_counter_after_regrant_window == 1
    assert observation.next_turn_window == (
        observation.second_instance,
        observation.regranted_instance,
    )
    assert observation.active_ticks_after_next_turn_window == (
        (observation.second_instance, 2),
        (observation.regranted_instance, 2),
    )


def test_grant_counter_scope_counterfactuals_are_rejected_by_same_oracle() -> None:
    correct = GrantScopeObservation(
        first_instance=1,
        second_instance=2,
        regranted_instance=3,
        first_window=(1, 2),
        repeated_same_turn_window=(),
        revoked_instance=1,
        active_after_revoke=(2,),
        after_revoke_window=(),
        revoked_counter_removed=True,
        surviving_counter_preserved=True,
        active_after_regrant=(2, 3),
        after_regrant_window=(3,),
        second_counter_after_regrant_window=1,
        next_turn_window=(2, 3),
        active_after_next_turn_window=(2, 3),
        active_ticks_after_next_turn_window=((2, 2), (3, 2)),
        surviving_ticks_after_next_turn_window=2,
    )
    assert _scope_violations(correct) == set()

    assert "G1" in _scope_violations(replace(correct, first_window=(1,)))
    assert "G1" in _scope_violations(replace(correct, second_instance=1))
    assert "G2" in _scope_violations(replace(correct, repeated_same_turn_window=(2,)))
    assert "G2" in _scope_violations(replace(correct, second_counter_after_regrant_window=0))
    assert "G3" in _scope_violations(replace(correct, active_after_revoke=(1, 2)))
    assert "G3" in _scope_violations(replace(correct, after_revoke_window=(1,)))
    assert "G3" in _scope_violations(replace(correct, revoked_counter_removed=False))
    assert "G3" in _scope_violations(replace(correct, surviving_counter_preserved=False))
    assert "G4" in _scope_violations(replace(correct, regranted_instance=1))
    assert "G4" in _scope_violations(replace(correct, after_regrant_window=(2, 3)))
    assert "G5" in _scope_violations(replace(correct, next_turn_window=(1, 2, 3)))
    assert "G5" in _scope_violations(
        replace(correct, active_ticks_after_next_turn_window=((2, 2), (3, 1)))
    )
    assert "G5" in _scope_violations(replace(correct, surviving_ticks_after_next_turn_window=1))
