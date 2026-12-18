"""Production rule-layer tests for equipped 古锭刀 and 诸葛连弩 weapon effects."""

from __future__ import annotations

import pytest

from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.trace import DecisionRecord
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import DamageNature
from sgs.rules.standard_military.basic import (
    PEACH,
    SLASH,
    WINE,
    BasicCardRules,
    BasicRuleViolation,
    BasicUseStatus,
)
from sgs.rules.standard_military.equipment import GUDINGDAO, ZHUGE_CROSSBOW
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime

P1, P2, P3, P4 = PlayerId(1), PlayerId(2), PlayerId(3), PlayerId(4)


def _runtime(
    hands: dict[int, tuple[str, ...]], *, seats: tuple[int, ...] = (1, 2)
) -> tuple[GameRuntime, BasicCardRules, MemoryRecorder, dict[int, list[CardId]]]:
    return _basic_runtime(hands, seats=seats)


def _equip(state: GameState, player: PlayerId, name: str) -> CardId:
    card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return card


def _decisions(recorder: MemoryRecorder) -> list[DecisionRecord]:
    return [record for record in recorder.records if isinstance(record, DecisionRecord)]


def test_gudingdao_extends_range_to_two_and_adds_one_damage_against_handless_target() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH,), 2: ()}, seats=(1, 2, 3, 4))
    state = runtime.state
    (slash,) = ids[1]
    gudingdao = _equip(state, P1, GUDINGDAO)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P3))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.weapon_bonus == 1 and outcome.wine_bonus == 0
    damage = outcome.damage
    assert damage is not None
    assert (damage.requested, damage.dealt) == (2, 2)
    assert (damage.nature, damage.hp_after_resolution) == (DamageNature.NORMAL, 2)
    assert state.players[P3].health == 2 and state.players[P2].health == 4
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == (gudingdao,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (slash,)
    assert _decisions(recorder) == []


def test_gudingdao_bonus_requires_target_to_have_no_hand_at_damage() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (SLASH,), 2: (PEACH,)}, seats=(1, 2, 3, 4))
    state = runtime.state
    (slash,) = ids[1]
    (peach,) = ids[2]
    _equip(state, P1, GUDINGDAO)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.weapon_bonus == 0
    assert outcome.damage is not None and outcome.damage.requested == 1
    assert state.players[P2].health == 3
    assert state.hand(P2) == (peach,)


def test_gudingdao_damage_bonus_stacks_with_wine_bonus() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (WINE, SLASH, PEACH, PEACH)})
    state = runtime.state
    wine, slash, first_peach, second_peach = ids[1]
    _equip(state, P1, GUDINGDAO)
    enter_play(runtime, 1, 1)

    armed = drive(runtime, rules.use_wine(P1, wine))
    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert armed.status is BasicUseStatus.WINE_ARMED
    assert outcome.status is BasicUseStatus.DAMAGED
    assert (outcome.wine_bonus, outcome.weapon_bonus) == (1, 1)
    assert outcome.damage is not None
    assert (outcome.damage.requested, outcome.damage.dealt) == (3, 3)
    assert state.players[P2].health == 1
    assert state.hand(P1) == (first_peach, second_peach)


def test_gudingdao_range_two_still_rejects_a_distance_three_target() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (SLASH,), 2: (), 3: (), 4: ()}, seats=(1, 2, 3, 4, 5, 6)
    )
    state = runtime.state
    (slash,) = ids[1]
    _equip(state, P1, GUDINGDAO)
    enter_play(runtime, 1, 1)
    before = state.snapshot()
    initial_records = len(recorder.records)

    with pytest.raises(BasicRuleViolation, match="outside the attack range 2"):
        drive(runtime, rules.use_slash(P1, slash, P4))

    assert state.snapshot() == before and len(recorder.records) == initial_records
    assert state.hand(P1) == (slash,)


def test_slash_without_weapon_rejects_base_distance_two_target() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (SLASH,), 2: ()}, seats=(1, 2, 3, 4))
    state = runtime.state
    (slash,) = ids[1]
    enter_play(runtime, 1, 1)

    with pytest.raises(BasicRuleViolation, match="base attack range one"):
        drive(runtime, rules.use_slash(P1, slash, P3))

    assert state.hand(P1) == (slash,)


def test_zhuge_crossbow_removes_per_turn_slash_limit_but_keeps_range_one() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (SLASH, SLASH, SLASH)})
    state = runtime.state
    first_slash, second_slash, third_slash = ids[1]
    crossbow = _equip(state, P1, ZHUGE_CROSSBOW)
    enter_play(runtime, 1, 1)

    outcomes = [
        drive(runtime, rules.use_slash(P1, card, P2))
        for card in (first_slash, second_slash, third_slash)
    ]

    assert [outcome.status for outcome in outcomes] == [BasicUseStatus.DAMAGED] * 3
    assert [outcome.damage.requested for outcome in outcomes if outcome.damage is not None] == [
        1,
        1,
        1,
    ]
    assert state.players[P2].health == 1
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == (crossbow,)
    assert state.hand(P1) == ()


def test_zhuge_crossbow_attack_range_stays_one() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (SLASH,), 2: ()}, seats=(1, 2, 3, 4))
    state = runtime.state
    (slash,) = ids[1]
    _equip(state, P1, ZHUGE_CROSSBOW)
    enter_play(runtime, 1, 1)

    with pytest.raises(BasicRuleViolation, match="base attack range one"):
        drive(runtime, rules.use_slash(P1, slash, P3))

    assert state.hand(P1) == (slash,)


def test_two_weapons_in_equipment_zone_fail_closed_before_any_use() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH,), 2: ()})
    state = runtime.state
    (slash,) = ids[1]
    _equip(state, P1, GUDINGDAO)
    _equip(state, P1, ZHUGE_CROSSBOW)
    enter_play(runtime, 1, 1)
    before = state.snapshot()
    initial_records = len(recorder.records)

    with pytest.raises(BasicRuleViolation, match="does not implement equipment"):
        drive(runtime, rules.use_slash(P1, slash, P2))

    assert state.snapshot() == before and len(recorder.records) == initial_records
    assert state.hand(P1) == (slash,)
