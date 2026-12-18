"""Production rule-layer tests for the 青釭剑 armor-ignoring weapon effect."""

from __future__ import annotations

import pytest

from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.trace import DecisionRecord
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import DamageNature, is_red
from sgs.rules.standard_military.armor import equipped_bagua_card
from sgs.rules.standard_military.basic import (
    FIRE_SLASH,
    SLASH,
    BasicCardRules,
    BasicUseStatus,
)
from sgs.rules.standard_military.equipment import BAGUA, QINGGANG
from sgs.rules.standard_military.play import CHAIN_KEY, CHAIN_NAMESPACE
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


def _runtime(
    hands: dict[int, tuple[str, ...]], *, seats: tuple[int, ...] = (1, 2)
) -> tuple[GameRuntime, BasicCardRules, MemoryRecorder, dict[int, list[CardId]]]:
    return _basic_runtime(hands, seats=seats)


def _equip_card(state: GameState, player: PlayerId, name: str) -> CardId:
    card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return card


def _give_card(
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


def _decisions(recorder: MemoryRecorder) -> list[DecisionRecord]:
    return [record for record in recorder.records if isinstance(record, DecisionRecord)]


def test_qinggang_sword_ignores_renwang_shield_invalidation_on_black_slash() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH,), 2: ()})
    state = runtime.state
    slash = ids[1][0]
    _equip_card(state, P1, QINGGANG)
    renwang = _equip_card(state, P2, RENWANG)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.invalidated_by is None
    assert outcome.damage is not None
    assert (outcome.damage.requested, outcome.damage.dealt) == (1, 1)
    assert state.players[P2].health == 3
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == (renwang,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (slash,)
    assert _decisions(recorder) == []


@pytest.mark.parametrize(
    ("face", "expected_nature"),
    [(SLASH, DamageNature.NORMAL), (FIRE_SLASH, DamageNature.FIRE)],
)
def test_qinggang_sword_ignores_vine_armor_invalidation_and_fire_bonus(
    face: str, expected_nature: DamageNature
) -> None:
    runtime, rules, _recorder, ids = _runtime({1: (face,), 2: ()})
    state = runtime.state
    slash = ids[1][0]
    _equip_card(state, P1, QINGGANG)
    _equip_card(state, P2, VINE)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.invalidated_by is None
    damage = outcome.damage
    assert damage is not None
    assert (damage.requested, damage.dealt, damage.nature) == (1, 1, expected_nature)
    assert state.players[P2].health == 3
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (slash,)


def test_qinggang_sword_suppresses_bagua_judgment_offer() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH,), 2: ()})
    state = runtime.state
    slash = ids[1][0]
    _equip_card(state, P1, QINGGANG)
    bagua = _equip_card(state, P2, BAGUA)
    enter_play(runtime, 1, 1)
    deck_before = state.cards_in(ZoneRef(ZoneKind.DECK))

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.bagua is None
    assert outcome.damage is not None and outcome.damage.dealt == 1
    assert state.players[P2].health == 3
    assert equipped_bagua_card(state, P2) == bagua
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == deck_before
    assert _decisions(recorder) == []


def test_qinggang_sword_attack_range_two_reaches_distance_two() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (SLASH,), 2: (), 3: ()}, seats=(1, 2, 3, 4))
    state = runtime.state
    slash = ids[1][0]
    _equip_card(state, P1, QINGGANG)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P3))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.damage is not None and outcome.damage.dealt == 1
    assert state.players[P3].health == 3


def test_qinggang_sword_borrow_forced_slash_ignores_victim_renwang_shield() -> None:
    runtime, rules, _recorder, ids, responder = _borrow_runtime({1: (BORROW_SWORD,), 2: (), 3: ()})
    state = runtime.state
    borrow = ids[1][0]
    black_slash = _give_card(state, P2, SLASH, red=False)
    qinggang = _borrow_equip(state, P2, QINGGANG)
    renwang = _borrow_equip(state, P3, RENWANG)
    responder.slash_script.append((P2, black_slash))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_borrow_sword(P1, borrow, P2, P3))

    forced = outcome.slash
    assert forced is not None
    assert forced.invalidated_by is None
    assert not forced.evaded and forced.bagua is None
    assert forced.damage is not None and forced.damage.dealt == 1
    assert state.players[P3].health == 3
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P3)) == (renwang,)
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == (qinggang,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (black_slash, borrow)


def test_qinggang_sword_borrow_forced_slash_suppresses_victim_bagua() -> None:
    runtime, rules, _recorder, ids, responder = _borrow_runtime({1: (BORROW_SWORD,), 2: (), 3: ()})
    state = runtime.state
    borrow = ids[1][0]
    slash = _give_card(state, P2, SLASH)
    _borrow_equip(state, P2, QINGGANG)
    bagua = _borrow_equip(state, P3, BAGUA)
    responder.slash_script.append((P2, slash))
    enter_play(runtime, 1, 1)
    deck_before = state.cards_in(ZoneRef(ZoneKind.DECK))

    outcome = drive(runtime, rules.use_borrow_sword(P1, borrow, P2, P3))

    forced = outcome.slash
    assert forced is not None
    assert forced.invalidated_by is None
    assert forced.bagua is None
    assert not forced.evaded
    assert forced.damage is not None and forced.damage.dealt == 1
    assert state.players[P3].health == 3
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P3)) == (bagua,)
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == deck_before


def test_qinggang_sword_skips_primary_vine_fire_bonus_but_not_chained_other_vine() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (FIRE_SLASH,), 2: (), 3: ()}, seats=(1, 2, 3))
    state = runtime.state
    slash = ids[1][0]
    _equip_card(state, P1, QINGGANG)
    _equip_card(state, P2, VINE)
    _equip_card(state, P3, VINE)
    runtime.set_mark(P2, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    runtime.set_mark(P3, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    damage = outcome.damage
    assert damage is not None
    assert (damage.requested, damage.dealt, damage.nature) == (1, 1, DamageNature.FIRE)
    [follow_up] = damage.follow_up
    assert (follow_up.requested, follow_up.dealt, follow_up.nature) == (2, 2, DamageNature.FIRE)
    assert state.players[P2].health == 3 and state.players[P3].health == 2
