"""Baseline-grounded health floor and chain propagation value checks."""

from __future__ import annotations

from sgs.contracts.ids import PlayerId
from sgs.contracts.trace import EventRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import DamageNature
from sgs.rules.standard_military.basic import (
    PEACH,
    SLASH,
    WINE,
    BasicUseStatus,
)
from sgs.rules.standard_military.play import CHAIN_KEY, CHAIN_NAMESPACE
from tests.helpers import drive, enter_play
from tests.test_rule_chain_semantics import _runtime as _chain_runtime
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)


def test_production_damage_above_current_health_floors_at_zero_and_needs_one_peach() -> None:
    runtime, rules, recorder, ids = _basic_runtime({1: (WINE, SLASH, PEACH, PEACH), 2: ()})
    state = runtime.state
    state.players[P2].health = 1
    enter_play(runtime, 1, 1)
    wine, slash, first_peach, second_peach = ids[1]

    assert drive(runtime, rules.use_wine(P1, wine)).status is BasicUseStatus.WINE_ARMED
    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED and outcome.damage is not None
    damage = outcome.damage
    assert (damage.requested, damage.dealt, damage.hp_reduced) == (2, 2, 1)
    assert (damage.hp_before, damage.hp_after_application, damage.hp_after_resolution) == (
        1,
        0,
        1,
    )
    dying = damage.dying
    assert dying is not None and dying.rescued and not dying.died
    assert dying.entered_at_health == 0 and dying.health_after == 1
    assert [(rescue.rescuer, rescue.card) for rescue in dying.rescues] == [(P1, first_peach)]
    [rescue] = dying.rescues
    assert (
        rescue.recovery.health_before,
        rescue.recovery.health_after,
        rescue.recovery.recovered,
    ) == (0, 1, 1)
    assert state.players[P2].alive and state.players[P2].health == 1
    assert state.hand(P1) == (second_peach,)
    assert state.hand(P2) == ()
    assert state.locations[slash] == ZoneRef(ZoneKind.DISCARD)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    assert [
        (record.targets, record.payload["amount"])
        for record in events
        if record.timing == "damage.after"
    ] == [((P2,), 2)]


def test_chain_propagates_actual_health_reduction_not_damage_value_above_health() -> None:
    runtime, rules, recorder, _cards = _chain_runtime(seats=(P1, P2, P3))
    state = runtime.state
    runtime.set_phase_context(1, P1, "play")
    runtime.set_mark(P2, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    runtime.set_mark(P3, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    state.players[P2].health = 1

    outcome = drive(
        runtime,
        rules.context.resolve_damage(P1, P2, 3, nature=DamageNature.FIRE),
    )

    assert (outcome.requested, outcome.dealt, outcome.hp_reduced) == (3, 3, 1)
    assert (outcome.hp_before, outcome.hp_after_application) == (1, 0)
    assert outcome.dying is not None and outcome.dying.entered_at_health == 0
    assert outcome.dying.died and not state.players[P2].alive
    assert len(outcome.follow_up) == 1
    follow_up = outcome.follow_up[0]
    assert (follow_up.requested, follow_up.dealt, follow_up.hp_reduced) == (1, 1, 1)
    assert state.players[P3].alive and state.players[P3].health == 3
    assert runtime.mark(P2, CHAIN_NAMESPACE, CHAIN_KEY) == 0
    assert runtime.mark(P3, CHAIN_NAMESPACE, CHAIN_KEY) == 0
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    assert [
        (record.targets, record.payload["amount"])
        for record in events
        if record.timing == "damage.before"
    ] == [((P2,), 3), ((P3,), 1)]
    assert [
        (record.targets, record.payload["amount"])
        for record in events
        if record.timing == "damage.after"
    ] == [((P2,), 3), ((P3,), 1)]
