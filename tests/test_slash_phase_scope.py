"""Production evidence for the concrete play-phase Slash usage limit.

Source: bahamut-2018.3-16 sn=121 lists 出牌阶段限一次 for each Slash face,
sn=115 A.6 ties 出牌阶段限一次 to each concrete play phase and idle timing,
and sn=120 footnotes [36]/[53] distinguish turn-scoped Wine from the Slash
usage counter, which keeps incrementing even when an effect waives the cap.
Production stores the Slash usage mark under the runtime's concrete phase
instance, while Wine method-1 usage and the pending Wine bonus remain
turn-scoped.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

import pytest

from sgs.contracts.ids import PlayerId
from sgs.rules.standard_military.basic import (
    FIRE_SLASH,
    SLASH,
    THUNDER_SLASH,
    WINE,
    BasicRuleViolation,
    BasicUseStatus,
)
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime

P1, P2 = PlayerId(1), PlayerId(2)
USAGE_NAMESPACE = "standard_military.basic.rules"


@dataclass(frozen=True, slots=True)
class SlashPhaseObservation:
    first_phase_status: BasicUseStatus
    first_phase_victim_health: int
    same_phase_slash_blocked: bool
    same_phase_block_leaves_state_unchanged: bool
    same_phase_block_leaves_records_unchanged: bool
    new_phase_slash_status: BasicUseStatus
    new_phase_victim_health: int
    new_phase_third_slash_blocked: bool
    second_phase_wine_blocked: bool
    second_phase_wine_block_leaves_state_unchanged: bool
    slash_phase_marks: tuple[int, ...]
    wine_marks_turn_scoped: tuple[tuple[str, int], ...]
    invariant_violations: tuple[str, ...]


def _usage_marks(state: Any, prefix: str) -> tuple[tuple[str, int], ...]:
    return tuple(
        sorted(
            (name, value)
            for (owner, namespace, name), value in state.marks.items()
            if owner == P1 and namespace == USAGE_NAMESPACE and name.startswith(prefix) and value
        )
    )


def _observe_phase_scoped_slash() -> SlashPhaseObservation:
    runtime, rules, recorder, ids = _runtime(
        {1: (SLASH, FIRE_SLASH, THUNDER_SLASH, WINE, WINE), 2: ()},
        seats=(1, 2),
    )
    state = runtime.state
    slash, fire_slash, thunder_slash, wine, second_wine = ids[1]

    enter_play(runtime, 1, 1)
    assert drive(runtime, rules.use_wine(P1, wine)).status is BasicUseStatus.WINE_ARMED
    first = drive(runtime, rules.use_slash(P1, slash, P2))
    first_phase_health = state.players[P2].health

    before_block_state = state.snapshot()
    before_block_records = len(recorder.records)
    with pytest.raises(BasicRuleViolation, match="already used a Slash in this play phase"):
        drive(runtime, rules.use_slash(P1, fire_slash, P2))
    same_phase_blocked = True
    same_phase_clean = (
        state.snapshot() == before_block_state and len(recorder.records) == before_block_records
    )
    same_phase_records = len(recorder.records) == before_block_records

    # A new concrete play phase under the same turn id starts a new Slash
    # quota, but Wine method 1 remains once per turn.
    enter_play(runtime, 1, 1)
    second = drive(runtime, rules.use_slash(P1, fire_slash, P2))
    new_phase_health = state.players[P2].health
    with pytest.raises(BasicRuleViolation, match="already used a Slash in this play phase"):
        drive(runtime, rules.use_slash(P1, thunder_slash, P2))
    new_phase_third_blocked = True

    before_wine_state = state.snapshot()
    with pytest.raises(BasicRuleViolation, match="already used Wine method 1 this turn"):
        drive(runtime, rules.use_wine(P1, second_wine))
    second_wine_blocked = True
    second_wine_clean = state.snapshot() == before_wine_state

    return SlashPhaseObservation(
        first_phase_status=first.status,
        first_phase_victim_health=first_phase_health,
        same_phase_slash_blocked=same_phase_blocked,
        same_phase_block_leaves_state_unchanged=same_phase_clean,
        same_phase_block_leaves_records_unchanged=same_phase_records,
        new_phase_slash_status=second.status,
        new_phase_victim_health=new_phase_health,
        new_phase_third_slash_blocked=new_phase_third_blocked,
        second_phase_wine_blocked=second_wine_blocked,
        second_phase_wine_block_leaves_state_unchanged=second_wine_clean,
        slash_phase_marks=tuple(value for _name, value in _usage_marks(state, "slash_used:")),
        wine_marks_turn_scoped=tuple(
            (name, value) for name, value in _usage_marks(state, "wine_used:")
        ),
        invariant_violations=tuple(state.invariant_violations()),
    )


def _slash_phase_violations(observation: SlashPhaseObservation) -> set[str]:
    violations: set[str] = set()
    if observation.first_phase_status is not BasicUseStatus.DAMAGED:
        violations.add("SP1_FIRST_SLASH")
    if observation.first_phase_victim_health != 2:
        violations.add("SP1_WINE_AND_SLASH_DAMAGE")
    if not observation.same_phase_slash_blocked:
        violations.add("SP2_SAME_PHASE_CAP")
    if not observation.same_phase_block_leaves_state_unchanged:
        violations.add("SP2_BLOCKED_NO_STATE")
    if not observation.same_phase_block_leaves_records_unchanged:
        violations.add("SP2_BLOCKED_NO_RECORD")
    if observation.new_phase_slash_status is not BasicUseStatus.DAMAGED:
        violations.add("SP3_NEW_PHASE_RESET")
    if observation.new_phase_victim_health != 1:
        violations.add("SP3_NEW_PHASE_DAMAGE")
    if not observation.new_phase_third_slash_blocked:
        violations.add("SP3_NEW_PHASE_CAP")
    if not observation.second_phase_wine_blocked:
        violations.add("SP4_WINE_TURN_SCOPE")
    if not observation.second_phase_wine_block_leaves_state_unchanged:
        violations.add("SP4_BLOCKED_NO_STATE")
    if observation.slash_phase_marks != (1, 1):
        violations.add("SP5_PHASE_MARKS")
    if observation.wine_marks_turn_scoped != (("wine_used:turn:1:1", 1),):
        violations.add("SP5_WINE_TURN_MARK")
    if observation.invariant_violations:
        violations.add("SP6_INVARIANTS")
    return violations


def test_slash_limit_resets_only_on_a_new_concrete_play_phase() -> None:
    observation = _observe_phase_scoped_slash()
    assert _slash_phase_violations(observation) == set()


def test_slash_phase_scope_oracle_rejects_counterfactual_mutations() -> None:
    valid = _observe_phase_scoped_slash()
    cases = [
        (replace(valid, first_phase_status=BasicUseStatus.EVADED), "SP1_FIRST_SLASH"),
        (replace(valid, first_phase_victim_health=3), "SP1_WINE_AND_SLASH_DAMAGE"),
        (replace(valid, same_phase_slash_blocked=False), "SP2_SAME_PHASE_CAP"),
        (
            replace(valid, same_phase_block_leaves_state_unchanged=False),
            "SP2_BLOCKED_NO_STATE",
        ),
        (
            replace(valid, same_phase_block_leaves_records_unchanged=False),
            "SP2_BLOCKED_NO_RECORD",
        ),
        (replace(valid, new_phase_slash_status=BasicUseStatus.EVADED), "SP3_NEW_PHASE_RESET"),
        (replace(valid, new_phase_victim_health=2), "SP3_NEW_PHASE_DAMAGE"),
        (replace(valid, new_phase_third_slash_blocked=False), "SP3_NEW_PHASE_CAP"),
        (replace(valid, second_phase_wine_blocked=False), "SP4_WINE_TURN_SCOPE"),
        (
            replace(valid, second_phase_wine_block_leaves_state_unchanged=False),
            "SP4_BLOCKED_NO_STATE",
        ),
        (replace(valid, slash_phase_marks=(1,)), "SP5_PHASE_MARKS"),
        (replace(valid, wine_marks_turn_scoped=()), "SP5_WINE_TURN_MARK"),
        (replace(valid, invariant_violations=("broken",)), "SP6_INVARIANTS"),
    ]
    for mutated, code in cases:
        assert code in _slash_phase_violations(mutated)
