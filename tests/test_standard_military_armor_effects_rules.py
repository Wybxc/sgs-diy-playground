"""Production rule-layer tests for 仁王盾 and 藤甲 effects."""

from __future__ import annotations

import pytest

from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.trace import DecisionRecord
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import DamageNature, is_red
from sgs.rules.standard_military.basic import (
    FIRE_SLASH,
    PEACH,
    SLASH,
    BasicCardRules,
    BasicUseStatus,
)
from sgs.rules.standard_military.equipment import (
    BAGUA,
    EquipmentCardRules,
    EquipmentRuleViolation,
    EquipUseStatus,
)
from sgs.rules.standard_military.tricks import BORROW_SWORD
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime
from tests.test_standard_military_borrow_sword import (
    _equip as _borrow_equip,
)
from tests.test_standard_military_borrow_sword import (
    _runtime as _borrow_runtime,
)

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
RENWANG = "仁王盾"
VINE = "藤甲"


def _runtime() -> tuple[GameRuntime, BasicCardRules, MemoryRecorder, dict[int, list[CardId]]]:
    return _basic_runtime({}, seats=(1, 2))


def _give_from_deck(
    state: GameState,
    player: PlayerId,
    name: str,
    *,
    red: bool | None = None,
) -> CardId:
    card = next(
        item
        for item in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[item].name == name and (red is None or is_red(state.cards[item]) == red)
    )
    state.move_cards((card,), ZoneRef(ZoneKind.HAND, player))
    return card


def _equip_from_deck(state: GameState, player: PlayerId, name: str) -> CardId:
    card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return card


def _decisions(recorder: MemoryRecorder) -> list[DecisionRecord]:
    return [record for record in recorder.records if isinstance(record, DecisionRecord)]


def test_renwang_shield_invalidates_black_physical_slash_before_any_evade_request() -> None:
    runtime, rules, recorder, _ids = _runtime()
    state = runtime.state
    slash = _give_from_deck(state, P1, SLASH, red=False)
    renwang = _equip_from_deck(state, P2, RENWANG)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.INVALIDATED
    assert outcome.invalidated_by == RENWANG
    assert outcome.response is None and outcome.response_use is None
    assert outcome.damage is None and outcome.bagua is None
    assert state.players[P2].health == 4
    assert state.hand(P1) == ()
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == (renwang,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (slash,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert _decisions(recorder) == []


def test_renwang_shield_allows_red_physical_slash_to_deal_damage() -> None:
    runtime, rules, _recorder, _ids = _runtime()
    state = runtime.state
    slash = _give_from_deck(state, P1, SLASH, red=True)
    _equip_from_deck(state, P2, RENWANG)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.invalidated_by is None
    assert outcome.damage is not None and outcome.damage.dealt == 1
    assert state.players[P2].health == 3
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (slash,)


def test_vine_armor_invalidates_normal_slash_but_not_fire_slash() -> None:
    runtime, rules, _recorder, _ids = _runtime()
    state = runtime.state
    normal = _give_from_deck(state, P1, SLASH)
    _equip_from_deck(state, P2, VINE)
    enter_play(runtime, 1, 1)

    invalidated = drive(runtime, rules.use_slash(P1, normal, P2))

    assert invalidated.status is BasicUseStatus.INVALIDATED
    assert invalidated.invalidated_by == VINE
    assert invalidated.damage is None
    assert state.players[P2].health == 4
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (normal,)

    runtime2, rules2, _recorder2, _ids2 = _runtime()
    state2 = runtime2.state
    fire = _give_from_deck(state2, P1, FIRE_SLASH)
    _equip_from_deck(state2, P2, VINE)
    enter_play(runtime2, 1, 1)

    damaged = drive(runtime2, rules2.use_slash(P1, fire, P2))

    assert damaged.status is BasicUseStatus.DAMAGED
    assert damaged.invalidated_by is None
    damage = damaged.damage
    assert damage is not None
    assert (damage.requested, damage.dealt, damage.nature) == (2, 2, DamageNature.FIRE)
    assert state2.players[P2].health == 2
    assert state2.cards_in(ZoneRef(ZoneKind.DISCARD)) == (fire,)


@pytest.mark.parametrize("armor", [RENWANG, VINE])
def test_equipment_slice_accepts_extra_armors_in_armor_slot(armor: str) -> None:
    runtime, _basic, _recorder, ids = _basic_runtime({1: (armor, PEACH)}, seats=(1, 2))
    state = runtime.state
    card, peach = ids[1]
    rules = EquipmentCardRules(runtime)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_equip(P1, card))

    assert outcome.status is EquipUseStatus.EQUIPPED
    assert outcome.equipped == card
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == (card,)
    assert state.hand(P1) == (peach,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()


def test_equipment_slice_rejects_replacing_bagua_with_vine_armor() -> None:
    runtime, _basic, recorder, ids = _basic_runtime({1: (BAGUA, VINE)}, seats=(1, 2))
    state = runtime.state
    bagua, vine = ids[1]
    rules = EquipmentCardRules(runtime)
    enter_play(runtime, 1, 1)
    drive(runtime, rules.use_equip(P1, bagua))
    before = state.snapshot()
    initial_records = len(recorder.records)

    with pytest.raises(EquipmentRuleViolation, match="does not implement equipment replacement"):
        drive(runtime, rules.use_equip(P1, vine))

    assert state.snapshot() == before and len(recorder.records) == initial_records
    assert state.hand(P1) == (vine,)
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == (bagua,)


def test_borrow_sword_forced_slash_is_invalidated_by_victim_armor() -> None:
    runtime, rules, _recorder, ids, responder = _borrow_runtime({1: (BORROW_SWORD,), 2: (), 3: ()})
    state = runtime.state
    borrow = ids[1][0]
    black_slash = _give_from_deck(state, P2, SLASH, red=False)
    _borrow_equip(state, P2, "诸葛连弩")
    renwang = _borrow_equip(state, P3, RENWANG)
    responder.slash_script.append((P2, black_slash))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_borrow_sword(P1, borrow, P2, P3))

    forced = outcome.slash
    assert forced is not None
    assert forced.invalidated_by == RENWANG
    assert not forced.evaded and forced.damage is None and forced.bagua is None
    assert state.players[P3].health == 4
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P3)) == (renwang,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (black_slash, borrow)
    assert responder.asked == [(P2, "standard_military.tricks/borrow_sword_slash")]
