"""Production rule-layer tests for 仁王盾 and 藤甲 effects."""

from __future__ import annotations

import pytest

from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.trace import DecisionRecord
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import DamageNature, is_red
from sgs.rules.standard_military.armor import equipped_bagua_card
from sgs.rules.standard_military.basic import (
    EVADE,
    FIRE_SLASH,
    PEACH,
    SLASH,
    BasicCardRules,
    BasicUseStatus,
)
from sgs.rules.standard_military.equipment import (
    BAGUA,
    EquipmentCardRules,
    EquipUseStatus,
)
from sgs.rules.standard_military.tricks import (
    ARCHERY,
    BORROW_SWORD,
    NULLIFY,
    SAVAGE,
)
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime
from tests.test_standard_military_borrow_sword import (
    _equip as _borrow_equip,
)
from tests.test_standard_military_borrow_sword import (
    _runtime as _borrow_runtime,
)
from tests.test_standard_military_tricks import _responder_runtime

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
    assert (damage.requested, damage.dealt, damage.nature) == (1, 2, DamageNature.FIRE)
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


def test_equipment_slice_replaces_bagua_with_vine_armor() -> None:
    runtime, _basic, _recorder, ids = _basic_runtime({1: (BAGUA, VINE)}, seats=(1, 2))
    state = runtime.state
    bagua, vine = ids[1]
    rules = EquipmentCardRules(runtime)
    enter_play(runtime, 1, 1)
    drive(runtime, rules.use_equip(P1, bagua))

    outcome = drive(runtime, rules.use_equip(P1, vine))

    assert outcome.equipped == vine and outcome.replaced == bagua
    assert state.hand(P1) == ()
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == (vine,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (bagua,)
    assert equipped_bagua_card(state, P1) is None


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


def test_vine_armor_invalidates_savage_assault_without_opening_response() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (SAVAGE,), 2: ()}, seats=(1, 2)
    )
    state = runtime.state
    savage = ids[1][0]
    _equip_from_deck(state, P2, VINE)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_savage(P1, savage))

    [result] = outcome.results
    assert result.target == P2
    assert result.invalidated_by == VINE
    assert result.slash is None and result.damage is None and result.response_use is None
    assert state.players[P2].health == 4
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (savage,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert responder.savage_asked == []
    assert _decisions(recorder) == []


def test_vine_armor_invalidates_archery_attack_without_evade_prompt() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (ARCHERY,), 2: (EVADE,)}, seats=(1, 2)
    )
    state = runtime.state
    archery = ids[1][0]
    evade = ids[2][0]
    _equip_from_deck(state, P2, VINE)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_archery(P1, archery))

    [result] = outcome.results
    assert result.target == P2
    assert result.invalidated_by == VINE
    assert result.evade is None and result.damage is None and result.response_use is None
    assert result.bagua is None
    assert state.players[P2].health == 4
    assert state.hand(P2) == (evade,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (archery,)
    assert responder.archery_asked == []
    assert _decisions(recorder) == []


@pytest.mark.parametrize(
    ("trick", "response", "method", "script_attr", "asked_attr"),
    [
        (SAVAGE, SLASH, "use_savage", "savage_script", "savage_asked"),
        (ARCHERY, EVADE, "use_archery", "archery_script", "archery_asked"),
    ],
)
def test_renwang_shield_does_not_invalidate_normal_area_tricks(
    trick: str,
    response: str,
    method: str,
    script_attr: str,
    asked_attr: str,
) -> None:
    runtime, rules, _recorder, ids, responder = _responder_runtime(
        {1: (trick,), 2: (response,)}, seats=(1, 2)
    )
    state = runtime.state
    card = ids[1][0]
    held = ids[2][0]
    _equip_from_deck(state, P2, RENWANG)
    getattr(responder, script_attr).append((P2, None))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, getattr(rules, method)(P1, card))

    [result] = outcome.results
    assert result.invalidated_by is None
    assert result.damage is not None and result.damage.dealt == 1
    assert state.players[P2].health == 3
    assert state.hand(P2) == (held,)
    assert len(getattr(responder, asked_attr)) == 1


def test_vine_armor_invalidates_before_any_nullification_window() -> None:
    runtime, rules, _recorder, ids, responder = _responder_runtime(
        {1: (SAVAGE,), 2: (NULLIFY,)}, seats=(1, 2)
    )
    state = runtime.state
    savage = ids[1][0]
    nullify = ids[2][0]
    _equip_from_deck(state, P2, VINE)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_savage(P1, savage))

    [result] = outcome.results
    assert result.canceled is False
    assert result.invalidated_by == VINE
    assert result.damage is None
    assert state.players[P2].health == 4
    assert state.hand(P2) == (nullify,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (savage,)
    assert responder.asked == []
    assert _decisions(_recorder) == []
