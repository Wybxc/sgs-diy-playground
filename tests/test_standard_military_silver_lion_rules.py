"""Production rule-layer tests for 白银狮子 damage cap and loss recovery."""

from __future__ import annotations

import pytest

from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.standard_military.armor import (
    ArmorEffectError,
    armor_profile,
    candidate_armor_names,
    equipped_armor,
    equipped_production_armor,
    production_armor_names,
)
from sgs.rules.standard_military.basic import (
    FIRE_SLASH,
    SLASH,
    WINE,
    BasicCardRules,
    BasicUseStatus,
)
from sgs.rules.standard_military.equipment import (
    BAGUA,
    GUDINGDAO,
    QINGGANG,
    SILVER_LION,
    EquipmentCardRules,
    EquipUseStatus,
)
from sgs.rules.standard_military.play import CHAIN_KEY, CHAIN_NAMESPACE
from sgs.rules.standard_military.tricks import (
    DISMANTLE,
    SNATCH,
    TrickCardArea,
    TrickUseStatus,
)
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime
from tests.test_standard_military_tricks import _responder_runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)


def _runtime(
    hands: dict[int, tuple[str, ...]], *, seats: tuple[int, ...] = (1, 2)
) -> tuple[GameRuntime, BasicCardRules, MemoryRecorder, dict[int, list[CardId]]]:
    return _basic_runtime(hands, seats=seats)


def _equip_from_deck(state: GameState, player: PlayerId, name: str) -> CardId:
    card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return card


def test_silver_lion_profile_is_production_only_and_exposes_cap_and_loss_recovery() -> None:
    profile = armor_profile(SILVER_LION)
    assert (profile.max_damage_per_instance, profile.recovers_on_loss) == (1, 1)
    assert not profile.invalidates_black_slash
    assert not profile.invalidates_normal_slash
    assert not profile.invalidates_area_tricks
    assert not profile.optional_judgment_evade
    assert profile.fire_damage_bonus == 0
    assert SILVER_LION in production_armor_names()
    assert SILVER_LION not in candidate_armor_names()

    runtime, _rules, _recorder, _ids = _runtime({}, seats=(1, 2))
    state = runtime.state
    _equip_from_deck(state, P1, SILVER_LION)
    assert equipped_production_armor(state, P1) == profile
    with pytest.raises(ArmorEffectError, match="outside the implemented candidate subset"):
        equipped_armor(state, P1)


def test_silver_lion_caps_wine_and_gudingdao_slash_damage_to_one() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (WINE, SLASH), 2: ()})
    state = runtime.state
    wine, slash = ids[1]
    _equip_from_deck(state, P1, GUDINGDAO)
    lion = _equip_from_deck(state, P2, SILVER_LION)
    enter_play(runtime, 1, 1)

    drive(runtime, rules.use_wine(P1, wine))
    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert (outcome.wine_bonus, outcome.weapon_bonus) == (1, 1)
    assert outcome.damage is not None
    assert (outcome.damage.requested, outcome.damage.dealt) == (1, 1)
    assert state.players[P2].health == 3
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == (lion,)


def test_silver_lion_caps_chained_fire_follow_up_damage_to_one() -> None:
    runtime, rules, _recorder, ids = _runtime(
        {1: (WINE, FIRE_SLASH), 2: (), 3: ()}, seats=(1, 2, 3)
    )
    state = runtime.state
    wine, slash = ids[1]
    _equip_from_deck(state, P3, SILVER_LION)
    runtime.set_mark(P2, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    runtime.set_mark(P3, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    enter_play(runtime, 1, 1)

    drive(runtime, rules.use_wine(P1, wine))
    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    damage = outcome.damage
    assert damage is not None
    assert (damage.requested, damage.dealt) == (2, 2)
    [follow_up] = damage.follow_up
    assert (follow_up.requested, follow_up.dealt) == (1, 1)
    assert state.players[P2].health == 2 and state.players[P3].health == 3


def test_qinggang_sword_ignores_silver_lion_damage_cap() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (WINE, SLASH), 2: ()})
    state = runtime.state
    wine, slash = ids[1]
    _equip_from_deck(state, P1, QINGGANG)
    _equip_from_deck(state, P2, SILVER_LION)
    enter_play(runtime, 1, 1)

    drive(runtime, rules.use_wine(P1, wine))
    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.damage is not None
    assert (outcome.damage.requested, outcome.damage.dealt) == (2, 2)
    assert state.players[P2].health == 2


def test_replacing_silver_lion_recovers_wounded_owner() -> None:
    runtime, _basic, _recorder, ids = _basic_runtime({1: (SILVER_LION, BAGUA)}, seats=(1, 2))
    state = runtime.state
    lion, bagua = ids[1]
    rules = EquipmentCardRules(runtime)
    enter_play(runtime, 1, 1)
    first = drive(runtime, rules.use_equip(P1, lion))
    assert first.status is EquipUseStatus.EQUIPPED and first.recovery is None
    state.players[P1].health = 2

    outcome = drive(runtime, rules.use_equip(P1, bagua))

    assert outcome.status is EquipUseStatus.EQUIPPED
    assert outcome.equipped == bagua and outcome.replaced == lion
    recovery = outcome.recovery
    assert recovery is not None
    assert (recovery.target, recovery.requested, recovery.recovered) == (P1, 1, 1)
    assert (recovery.health_before, recovery.health_after) == (2, 3)
    assert state.players[P1].health == 3
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == (bagua,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (lion,)


def test_replacing_silver_lion_at_full_health_does_not_recover() -> None:
    runtime, _basic, _recorder, ids = _basic_runtime({1: (SILVER_LION, BAGUA)}, seats=(1, 2))
    state = runtime.state
    lion, bagua = ids[1]
    rules = EquipmentCardRules(runtime)
    enter_play(runtime, 1, 1)
    drive(runtime, rules.use_equip(P1, lion))

    outcome = drive(runtime, rules.use_equip(P1, bagua))

    assert outcome.replaced == lion and outcome.recovery is None
    assert state.players[P1].health == 4
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (lion,)


def test_dismantle_of_equipped_silver_lion_recovers_wounded_owner() -> None:
    runtime, rules, _recorder, ids, responder = _responder_runtime(
        {1: (DISMANTLE,), 2: ()}, seats=(1, 2)
    )
    state = runtime.state
    dismantle = ids[1][0]
    lion = _equip_from_deck(state, P2, SILVER_LION)
    state.players[P2].health = 2
    responder.hidden_script.append((P1, 0))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_dismantle(P1, dismantle, P2))

    assert outcome.status is TrickUseStatus.DISCARDED
    assert outcome.chosen == lion and outcome.chosen_area is TrickCardArea.EQUIPMENT
    assert outcome.recovery is not None
    assert outcome.recovery.recovered == 1
    assert state.players[P2].health == 3
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (lion, dismantle)


def test_snatch_of_equipped_silver_lion_recovers_wounded_owner() -> None:
    runtime, rules, _recorder, ids, responder = _responder_runtime(
        {1: (SNATCH,), 2: ()}, seats=(1, 2)
    )
    state = runtime.state
    snatch = ids[1][0]
    lion = _equip_from_deck(state, P2, SILVER_LION)
    state.players[P2].health = 2
    responder.hidden_script.append((P1, 0))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_snatch(P1, snatch, P2))

    assert outcome.status is TrickUseStatus.GAINED
    assert outcome.chosen == lion and outcome.chosen_area is TrickCardArea.EQUIPMENT
    assert outcome.recovery is not None and outcome.recovery.recovered == 1
    assert state.players[P2].health == 3
    assert state.hand(P1) == (lion,)
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (snatch,)
