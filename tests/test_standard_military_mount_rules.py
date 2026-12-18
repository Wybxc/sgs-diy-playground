"""Production rule-layer tests for supported mount distance modifiers."""

from __future__ import annotations

import pytest

from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.standard_military.basic import (
    PEACH,
    SLASH,
    BasicCardRules,
    BasicRuleViolation,
    BasicUseStatus,
)
from sgs.rules.standard_military.equipment import (
    BAGUA,
    GUDINGDAO,
    ZHUGE_CROSSBOW,
    EquipmentCardRules,
    EquipmentRuleViolation,
    EquipUseStatus,
)
from sgs.rules.standard_military.tricks import (
    SNATCH,
    TrickCardRules,
    TrickRuleViolation,
    TrickUseStatus,
)
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
OFFENSIVE = "赤兔"
DEFENSIVE = "的卢"


def _basic(
    hands: dict[int, tuple[str, ...]], *, seats: tuple[int, ...] = (1, 2)
) -> tuple[GameRuntime, BasicCardRules, MemoryRecorder, dict[int, list[CardId]]]:
    return _basic_runtime(hands, seats=seats)


def _equip_from_deck(state: GameState, player: PlayerId, name: str) -> CardId:
    card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return card


def test_equipment_slice_accepts_all_four_supported_slots_together() -> None:
    runtime, _basic_rules, _recorder, ids = _basic({1: (BAGUA, GUDINGDAO, OFFENSIVE, DEFENSIVE)})
    state = runtime.state
    bagua, gudingdao, chitu, dilu = ids[1]
    rules = EquipmentCardRules(runtime)
    enter_play(runtime, 1, 1)

    outcomes = [
        drive(runtime, rules.use_equip(P1, card)) for card in (bagua, gudingdao, chitu, dilu)
    ]

    assert [outcome.status for outcome in outcomes] == [EquipUseStatus.EQUIPPED] * 4
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == (
        bagua,
        gudingdao,
        chitu,
        dilu,
    )
    assert state.hand(P1) == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()


def test_equip_rejects_replacement_in_occupied_offensive_mount_slot() -> None:
    runtime, _basic_rules, recorder, ids = _basic({1: (OFFENSIVE, "大宛")})
    state = runtime.state
    chitu, dawen = ids[1]
    rules = EquipmentCardRules(runtime)
    enter_play(runtime, 1, 1)
    first = drive(runtime, rules.use_equip(P1, chitu))
    assert first.equipped == chitu
    before = state.snapshot()
    initial_records = len(recorder.records)

    with pytest.raises(EquipmentRuleViolation, match="does not implement equipment replacement"):
        drive(runtime, rules.use_equip(P1, dawen))

    assert state.snapshot() == before and len(recorder.records) == initial_records
    assert state.hand(P1) == (dawen,)
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == (chitu,)


def test_two_offensive_mounts_in_equipment_zone_fail_closed_before_any_use() -> None:
    runtime, rules, recorder, ids = _basic({1: (SLASH,), 2: ()})
    state = runtime.state
    (slash,) = ids[1]
    _equip_from_deck(state, P1, OFFENSIVE)
    _equip_from_deck(state, P1, "大宛")
    enter_play(runtime, 1, 1)
    before = state.snapshot()
    initial_records = len(recorder.records)

    with pytest.raises(BasicRuleViolation, match="does not implement equipment"):
        drive(runtime, rules.use_slash(P1, slash, P2))

    assert state.snapshot() == before and len(recorder.records) == initial_records
    assert state.hand(P1) == (slash,)


def test_offensive_mount_brings_distance_two_slash_and_snatch_into_range() -> None:
    runtime, rules, _recorder, ids = _basic({1: (SLASH,), 2: ()}, seats=(1, 2, 3, 4))
    state = runtime.state
    (slash,) = ids[1]
    _equip_from_deck(state, P1, OFFENSIVE)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P3))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert state.players[P3].health == 3
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (slash,)

    runtime2, _basic_rules, _recorder2, ids2 = _basic(
        {1: (SNATCH,), 3: (PEACH,)}, seats=(1, 2, 3, 4)
    )
    state2 = runtime2.state
    snatch = ids2[1][0]
    peach = ids2[3][0]
    _equip_from_deck(state2, P1, OFFENSIVE)
    enter_play(runtime2, 1, 1)
    trick_rules = TrickCardRules(runtime2)

    snatch_outcome = drive(runtime2, trick_rules.use_snatch(P1, snatch, P3))

    assert snatch_outcome.status is TrickUseStatus.GAINED
    assert snatch_outcome.chosen == peach
    assert state2.hand(P1) == (peach,)
    assert state2.hand(P3) == ()


def test_defensive_mount_increases_incoming_distance_across_slash_and_snatch() -> None:
    runtime, rules, recorder, ids = _basic({1: (SLASH, PEACH), 2: (PEACH,)}, seats=(1, 2, 3, 4))
    state = runtime.state
    slash, _peach1 = ids[1]
    _equip_from_deck(state, P1, OFFENSIVE)
    _equip_from_deck(state, P3, DEFENSIVE)
    enter_play(runtime, 1, 1)
    before = state.snapshot()
    initial_records = len(recorder.records)

    with pytest.raises(BasicRuleViolation, match="base attack range one"):
        drive(runtime, rules.use_slash(P1, slash, P3))

    assert state.snapshot() == before and len(recorder.records) == initial_records

    runtime2, _basic_rules, _recorder2, ids2 = _basic(
        {1: (SNATCH,), 2: (PEACH,)}, seats=(1, 2, 3, 4)
    )
    state2 = runtime2.state
    snatch = ids2[1][0]
    _equip_from_deck(state2, P2, DEFENSIVE)
    enter_play(runtime2, 1, 1)
    trick_rules = TrickCardRules(runtime2)
    before2 = state2.snapshot()

    with pytest.raises(TrickRuleViolation, match="distance one"):
        drive(runtime2, trick_rules.use_snatch(P1, snatch, P2))

    assert state2.snapshot() == before2

    _equip_from_deck(state2, P1, OFFENSIVE)
    outcome = drive(runtime2, trick_rules.use_snatch(P1, snatch, P2))
    assert outcome.status is TrickUseStatus.GAINED


@pytest.mark.parametrize("card_name", [OFFENSIVE, GUDINGDAO, ZHUGE_CROSSBOW])
def test_supported_equipment_names_share_slot_validation(card_name: str) -> None:
    runtime, _basic_rules, _recorder, ids = _basic({1: (card_name, PEACH)})
    state = runtime.state
    card, peach = ids[1]
    rules = EquipmentCardRules(runtime)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_equip(P1, card))

    assert outcome.status is EquipUseStatus.EQUIPPED
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == (card,)
    assert state.hand(P1) == (peach,)
