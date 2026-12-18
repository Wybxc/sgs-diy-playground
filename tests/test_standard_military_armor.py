"""Candidate armor effects on the real target deck: nonformal, fail-closed prototypes."""

from __future__ import annotations

from typing import Any

import pytest

from sgs.contracts.choice import Selection
from sgs.contracts.ids import PlayerId
from sgs.engine.state import Card, ZoneKind, ZoneRef
from sgs.rules.domain import DamageNature
from sgs.rules.domain.cards import is_red
from sgs.rules.standard_military import build_target_deck
from sgs.rules.standard_military.armor import (
    ArmorEffectError,
    EquippedArmor,
    armor_invalidates_area_trick,
    armor_invalidates_slash,
    armor_judgment_evades,
    candidate_armor_names,
    equipped_armor,
    is_supported_candidate_armor,
)
from sgs.simulation import (
    PrototypeAction,
    PrototypeConfig,
    replay_prototype,
    run_prototype_game,
)
from sgs.simulation.standard_military_basic_use import (
    DUEL,
    FIRE_SLASH,
    MARK_NAMESPACE,
    PEACH,
    PROTOTYPE_RULES_VERSION,
    SLASH,
    THUNDER_SLASH,
    WINE,
    BasicUseResult,
)
from sgs.trace.serde import document_from_json, document_to_json
from tests.helpers import ScriptedPolicy, drive
from tests.test_standard_military_basic_use import (
    P1,
    P2,
    P3,
    _assert_rejected_without_change,
    _decisions,
    _discard,
    _give,
    _named,
    _one,
    _processing,
    _table,
)

P9 = PlayerId(9)


def _equipment(table: Any, player: PlayerId) -> tuple[int, ...]:
    return tuple(int(card) for card in table.state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, player)))


def _black(deck: tuple[Card, ...], name: str) -> Card:
    return next(card for card in _named(deck, name) if not is_red(card))


def _red(deck: tuple[Card, ...], name: str) -> Card:
    return next(card for card in _named(deck, name) if is_red(card))


def _give_armor(table: Any, deck: tuple[Card, ...], player: PlayerId, name: str, turn: int) -> Card:
    armor = _one(deck, name)
    _give(table, player, armor)
    table.enter_play(turn, player)
    assert drive(table.runtime, table.use_equip(player, armor.id)) == BasicUseResult(
        "equipped", player, armor.id, (player,)
    )
    return armor


def test_bagua_renwang_and_vine_profiles_are_supported_with_narrow_candidate_pure_effects() -> None:
    assert candidate_armor_names() == frozenset({"八卦阵", "仁王盾", "藤甲"})
    assert is_supported_candidate_armor("八卦阵")
    assert is_supported_candidate_armor("仁王盾")
    assert is_supported_candidate_armor("藤甲")
    assert not is_supported_candidate_armor("白银狮子")
    assert not is_supported_candidate_armor("古锭刀")

    deck = build_target_deck()
    expected = {
        "八卦阵": EquippedArmor("八卦阵", False, False, 0, True, False, None, 0),
        "仁王盾": EquippedArmor("仁王盾", True, False, 0, False, False, None, 0),
        "藤甲": EquippedArmor("藤甲", False, True, 1, False, True, None, 0),
    }
    profiles: dict[str, EquippedArmor] = {}
    for name, profile in expected.items():
        table = _table(players=4)
        assert equipped_armor(table.state, P1) is None
        armor = _one(deck, name)
        table.state.move_cards((armor.id,), ZoneRef(ZoneKind.EQUIPMENT, P1))
        assert equipped_armor(table.state, P1) == profile
        profiles[name] = profile

    bagua, renwang, vine = profiles["八卦阵"], profiles["仁王盾"], profiles["藤甲"]
    red_normal = _red(deck, SLASH)
    black_normal = _black(deck, SLASH)
    fire = _red(deck, FIRE_SLASH)
    thunder = _one(deck, THUNDER_SLASH)
    assert armor_invalidates_slash(renwang, black_normal)
    assert armor_invalidates_slash(renwang, thunder)
    assert not armor_invalidates_slash(renwang, red_normal)
    assert not armor_invalidates_slash(renwang, fire)

    assert armor_invalidates_slash(vine, red_normal)
    assert armor_invalidates_slash(vine, red_normal, nature=DamageNature.NORMAL)
    assert not armor_invalidates_slash(vine, red_normal, nature=DamageNature.FIRE)
    assert armor_invalidates_slash(vine, black_normal)
    assert not armor_invalidates_slash(vine, fire)
    assert not armor_invalidates_slash(vine, thunder)

    for slash_face in (red_normal, black_normal, fire, thunder):
        assert not armor_invalidates_slash(bagua, slash_face)
    assert armor_invalidates_area_trick(vine, "南蛮入侵")
    assert armor_invalidates_area_trick(vine, "万箭齐发")
    assert not armor_invalidates_area_trick(vine, "铁索连环")
    assert not armor_invalidates_area_trick(bagua, "南蛮入侵")
    assert not armor_invalidates_area_trick(renwang, "万箭齐发")
    for armor in (bagua, renwang, vine):
        for suit in ("heart", "diamond", "spade", "club"):
            candidate = next(card for card in deck if card.suit == suit)
            assert armor_judgment_evades(armor, candidate) is (
                armor is bagua and suit in ("heart", "diamond")
            )


def test_candidate_armor_query_rejects_unsupported_ambiguous_unknown_and_dead_state() -> None:
    deck = build_target_deck()
    other = _table(players=4)
    crossbow = _one(deck, "诸葛连弩")
    other.state.move_cards((crossbow.id,), ZoneRef(ZoneKind.EQUIPMENT, P1))
    assert equipped_armor(other.state, P1) is None

    unsupported = _table(players=4)
    lion = _one(deck, "白银狮子")
    unsupported.state.move_cards((lion.id,), ZoneRef(ZoneKind.EQUIPMENT, P1))
    with pytest.raises(ArmorEffectError, match="outside the implemented candidate subset"):
        equipped_armor(unsupported.state, P1)

    ambiguous = _table(players=4)
    for name in ("八卦阵", "仁王盾"):
        card = _one(deck, name)
        ambiguous.state.move_cards((card.id,), ZoneRef(ZoneKind.EQUIPMENT, P1))
    with pytest.raises(ArmorEffectError, match="multiple armor"):
        equipped_armor(ambiguous.state, P1)

    unknown_equipment = _table(players=4)
    slash = _one(deck, SLASH)
    unknown_equipment.state.move_cards((slash.id,), ZoneRef(ZoneKind.EQUIPMENT, P1))
    with pytest.raises(ArmorEffectError, match="unknown equipment"):
        equipped_armor(unknown_equipment.state, P1)

    dead = _table(players=4)
    dead.state.players[P1].alive = False
    with pytest.raises(ArmorEffectError, match="known living player"):
        equipped_armor(dead.state, P1)
    with pytest.raises(ArmorEffectError, match="known living player"):
        equipped_armor(dead.state, P9)


def test_use_equip_places_each_supported_armor_in_an_empty_slot_without_replacement() -> None:
    deck = build_target_deck()
    renwang = _one(deck, "仁王盾")
    first_vine, second_vine = _named(deck, "藤甲")
    bagua, lion = _one(deck, "八卦阵"), _one(deck, "白银狮子")
    table = _table(players=4)
    _give(table, P1, renwang, first_vine, second_vine, bagua, lion)
    table.enter_play(1, P1)

    _assert_rejected_without_change(
        table,
        table.use_equip(P1, lion.id),
        "requires a physical 可执行的候选装备",
    )
    assert _equipment(table, P1) == () and _discard(table) == () and _decisions(table) == []

    equipped = drive(table.runtime, table.use_equip(P1, renwang.id))
    assert equipped == BasicUseResult("equipped", P1, renwang.id, (P1,))
    assert _equipment(table, P1) == (int(renwang.id),)
    assert _discard(table) == () and _processing(table) == () and _decisions(table) == []
    assert table.runtime.mark(P1, MARK_NAMESPACE, "slash_used_phase_1") == 0
    assert table.runtime.mark(P1, MARK_NAMESPACE, "wine_method1_used_turn_1") == 0
    for other_armor in (first_vine, second_vine, bagua):
        _assert_rejected_without_change(
            table,
            table.use_equip(P1, other_armor.id),
            "does not implement replacing an occupied armor equipment slot",
        )
    assert _equipment(table, P1) == (int(renwang.id),)
    assert table.state.hand(P1) == (first_vine.id, second_vine.id, bagua.id, lion.id)

    alternative = _table(players=4)
    _give(alternative, P2, first_vine, bagua)
    alternative.enter_play(1, P2)
    assert drive(alternative.runtime, alternative.use_equip(P2, first_vine.id)).status == "equipped"
    assert _equipment(alternative, P2) == (int(first_vine.id),)
    _assert_rejected_without_change(
        alternative,
        alternative.use_equip(P2, bagua.id),
        "does not implement replacing an occupied armor equipment slot",
    )

    bagua_table = _table(players=4)
    _give(bagua_table, P2, bagua)
    bagua_table.enter_play(1, P2)
    assert drive(bagua_table.runtime, bagua_table.use_equip(P2, bagua.id)) == BasicUseResult(
        "equipped", P2, bagua.id, (P2,)
    )
    assert _equipment(bagua_table, P2) == (int(bagua.id),)


@pytest.mark.parametrize("name", ["白银狮子"])
def test_unsupported_candidate_armor_on_table_still_fails_closed(name: str) -> None:
    deck = build_target_deck()
    armor, slash = _one(deck, name), _one(deck, SLASH)
    table = _table(players=4)
    _give(table, P1, slash)
    table.enter_play(1, P1)
    table.state.move_cards((armor.id,), ZoneRef(ZoneKind.EQUIPMENT, P3))
    _assert_rejected_without_change(
        table,
        table.use_slash(P1, slash.id, P2),
        "equipment effects are outside this prototype slice; only passive candidate mounts",
    )


def test_public_actions_reject_ambiguous_directly_injected_supported_armor_zone() -> None:
    deck = build_target_deck()
    slash = _one(deck, SLASH)
    table = _table(players=4)
    _give(table, P1, slash)
    table.enter_play(1, P1)
    for name in ("八卦阵", "仁王盾"):
        armor = _one(deck, name)
        table.state.move_cards((armor.id,), ZoneRef(ZoneKind.EQUIPMENT, P1))
    _assert_rejected_without_change(
        table,
        table.use_slash(P1, slash.id, P2),
        "unsupported equipment state: multiple armor entries",
    )


def test_renwang_invalidates_black_normal_and_thunder_slashes_without_evade_request() -> None:
    deck = build_target_deck()
    black_normal, black_thunder = _black(deck, SLASH), _one(deck, THUNDER_SLASH)
    evade, crossbow = _one(deck, "闪"), _one(deck, "诸葛连弩")
    table = _table()  # Any unexpected Evade question would fail the test policy.
    _give_armor(table, deck, P2, "仁王盾", turn=1)
    _give(table, P2, evade)
    _give(table, P1, crossbow, black_normal, black_thunder)
    table.enter_play(2, P1)
    assert drive(table.runtime, table.use_equip(P1, crossbow.id)).status == "equipped"

    for count, slash in enumerate((black_normal, black_thunder), start=1):
        result = drive(table.runtime, table.use_slash(P1, slash.id, P2))
        assert result == BasicUseResult("invalidated", P1, slash.id, (P2,))
        assert result.damage is None and result.response_card is None
        assert table.runtime.mark(P1, MARK_NAMESPACE, "slash_used_phase_2") == count
        assert table.state.players[P2].health == 4
        assert table.state.hand(P2) == (evade.id,)
        assert _equipment(table, P2) == (_one(deck, "仁王盾").id,)

    assert _equipment(table, P1) == (int(crossbow.id),)
    assert _discard(table) == (black_normal.id, black_thunder.id)
    assert _processing(table) == () and _decisions(table) == []


@pytest.mark.parametrize(
    ("face", "nature"),
    [(SLASH, DamageNature.NORMAL), (FIRE_SLASH, DamageNature.FIRE)],
)
def test_renwang_does_not_invalidate_red_slashes(face: str, nature: DamageNature) -> None:
    deck = build_target_deck()
    red_slash = _red(deck, face)
    table = _table()
    _give_armor(table, deck, P2, "仁王盾", turn=1)
    _give(table, P1, red_slash)
    table.enter_play(2, P1)

    result = drive(table.runtime, table.use_slash(P1, red_slash.id, P2))
    assert result.status == "damaged" and result.damage is not None
    assert (result.damage.requested, result.damage.dealt) == (1, 1)
    assert result.damage.nature is nature
    assert (result.damage.hp_before, result.damage.hp_after_resolution) == (4, 3)
    assert table.state.players[P2].alive and table.state.players[P2].health == 3
    assert _discard(table) == (red_slash.id,) and _decisions(table) == []


def test_renwang_protects_only_its_owner_as_target_not_another_seat() -> None:
    deck = build_target_deck()
    black_normal = _black(deck, SLASH)
    table = _table()
    _give_armor(table, deck, P3, "仁王盾", turn=1)
    _give(table, P1, black_normal)
    table.enter_play(2, P1)

    result = drive(table.runtime, table.use_slash(P1, black_normal.id, P2))
    assert result.status == "damaged" and result.damage is not None
    assert (result.damage.requested, result.damage.dealt) == (1, 1)
    assert table.state.players[P2].health == 3
    assert _equipment(table, P3) == (_one(deck, "仁王盾").id,)
    assert table.state.hand(P2) == ()


def test_vine_invalidates_red_normal_slash_and_keeps_retained_evade_without_asking() -> None:
    deck = build_target_deck()
    red_normal, second_normal = _red(deck, SLASH), _black(deck, SLASH)
    evade = _one(deck, "闪")
    table = _table()  # Armor invalidation must happen before any Evade decision.
    vine = _give_armor(table, deck, P2, "藤甲", turn=1)
    _give(table, P2, evade)
    _give(table, P1, red_normal, second_normal)
    table.enter_play(2, P1)

    result = drive(table.runtime, table.use_slash(P1, red_normal.id, P2))
    assert result == BasicUseResult("invalidated", P1, red_normal.id, (P2,))
    assert result.damage is None and result.response_card is None
    assert table.runtime.mark(P1, MARK_NAMESPACE, "slash_used_phase_2") == 1
    assert table.state.players[P2].health == 4 and table.state.hand(P2) == (evade.id,)
    assert _equipment(table, P2) == (int(vine.id),)
    assert _discard(table) == (red_normal.id,) and _decisions(table) == []

    _assert_rejected_without_change(
        table,
        table.use_slash(P1, second_normal.id, P2),
        "one Slash use per entered play phase",
    )


def test_armor_invalidated_slash_consumes_wine_before_next_supported_crossbow_damage() -> None:
    deck = build_target_deck()
    crossbow, wine = _one(deck, "诸葛连弩"), _one(deck, WINE)
    first, second = _red(deck, SLASH), _black(deck, SLASH)
    table = _table()
    vine = _give_armor(table, deck, P2, "藤甲", turn=1)
    _give(table, P1, crossbow, wine, first, second)
    table.enter_play(2, P1)
    assert drive(table.runtime, table.use_equip(P1, crossbow.id)).status == "equipped"
    assert drive(table.runtime, table.use_wine(P1, wine.id)).status == "wine_armed"

    ineffective = drive(table.runtime, table.use_slash(P1, first.id, P2))
    assert ineffective == BasicUseResult("invalidated", P1, first.id, (P2,))
    assert table.runtime.mark(P1, MARK_NAMESPACE, "wine_pending_turn_plus_one") == 0
    assert table.runtime.mark(P1, MARK_NAMESPACE, "slash_used_phase_2") == 1
    assert table.state.players[P2].health == 4 and _equipment(table, P2) == (int(vine.id),)

    # The next Slash hits an unarmored other seat. Wine was already consumed by
    # the committed, armor-invalidated Slash, so this requests only base one.
    later = drive(table.runtime, table.use_slash(P1, second.id, P3))
    assert later.status == "damaged" and later.damage is not None
    assert (later.damage.requested, later.damage.dealt) == (1, 1)
    assert later.damage.nature is DamageNature.NORMAL
    assert table.state.players[P2].health == 4 and table.state.players[P3].health == 3
    assert table.runtime.mark(P1, MARK_NAMESPACE, "slash_used_phase_2") == 2
    assert _discard(table) == (wine.id, first.id, second.id) and _decisions(table) == []


@pytest.mark.parametrize(
    ("face", "nature", "amount"),
    [(FIRE_SLASH, DamageNature.FIRE, 2), (THUNDER_SLASH, DamageNature.THUNDER, 1)],
)
def test_vine_allows_elemental_slashes_and_only_adds_incoming_fire_damage(
    face: str, nature: DamageNature, amount: int
) -> None:
    deck = build_target_deck()
    slash = _one(deck, face)
    table = _table()
    vine = _give_armor(table, deck, P2, "藤甲", turn=1)
    _give(table, P1, slash)
    table.enter_play(2, P1)

    result = drive(table.runtime, table.use_slash(P1, slash.id, P2))
    assert result.status == "damaged" and result.damage is not None
    assert (result.damage.requested, result.damage.dealt) == (amount, amount)
    assert result.damage.nature is nature and not result.damage.prevented
    assert result.damage.hp_before == 4 and result.damage.hp_after_resolution == 4 - amount
    assert table.state.players[P2].alive and table.state.players[P2].health == 4 - amount
    assert result.damage.dying is None and _equipment(table, P2) == (int(vine.id),)
    assert _discard(table) == (slash.id,) and _decisions(table) == []


@pytest.mark.parametrize(
    ("use_wine", "use_guding", "expected_damage"),
    [(True, False, 3), (False, True, 3), (True, True, 4)],
)
def test_vine_fire_bonus_adds_to_candidate_wine_and_guding_incoming_damage(
    use_wine: bool, use_guding: bool, expected_damage: int
) -> None:
    deck = build_target_deck()
    fire, wine, guding = _one(deck, FIRE_SLASH), _one(deck, WINE), _one(deck, "古锭刀")
    table = _table()
    vine = _give_armor(table, deck, P2, "藤甲", turn=1)
    if use_guding:
        _give(table, P1, guding)
    if use_wine:
        _give(table, P1, wine)
    _give(table, P1, fire)
    table.enter_play(2, P1)
    if use_guding:
        assert drive(table.runtime, table.use_equip(P1, guding.id)).status == "equipped"
    if use_wine:
        assert drive(table.runtime, table.use_wine(P1, wine.id)).status == "wine_armed"
    assert table.state.hand(P2) == ()

    result = drive(table.runtime, table.use_slash(P1, fire.id, P2))
    assert result.status == "damaged" and result.damage is not None
    assert (result.damage.requested, result.damage.dealt) == (expected_damage, expected_damage)
    assert result.damage.nature is DamageNature.FIRE and not result.damage.prevented
    assert result.damage.hp_before == 4
    assert _equipment(table, P1) == ((int(guding.id),) if use_guding else ())
    if expected_damage < 4:
        assert (
            result.damage.dying is None and result.damage.hp_after_resolution == 4 - expected_damage
        )
        assert table.state.players[P2].alive and table.state.players[P2].health == 1
        assert _equipment(table, P2) == (int(vine.id),)
    else:
        # Base one, Wine +1, 古锭刀 +1 and incoming-fire 藤甲 +1 all contribute.
        assert result.damage.dying is not None and result.damage.dying.died
        assert result.damage.hp_after_application == 0 and result.damage.hp_after_resolution == 0
        assert not result.damage.alive_after_resolution and not table.state.players[P2].alive
        assert table.state.players[P2].health == 0 and _equipment(table, P2) == ()
    assert fire.id in _discard(table) and _processing(table) == () and _decisions(table) == []


def test_vine_never_adds_to_wearers_outgoing_slash_or_duel_damage() -> None:
    deck = build_target_deck()
    fire = _one(deck, FIRE_SLASH)
    outgoing = _table()
    armor = _give_armor(outgoing, deck, P1, "藤甲", turn=1)
    _give(outgoing, P1, fire)
    hit = drive(outgoing.runtime, outgoing.use_slash(P1, fire.id, P2))
    assert hit.status == "damaged" and hit.damage is not None
    assert (hit.damage.requested, hit.damage.dealt) == (1, 1)
    assert hit.damage.nature is DamageNature.FIRE and outgoing.state.players[P2].health == 3
    assert _equipment(outgoing, P1) == (int(armor.id),)

    duel = _one(deck, DUEL)
    incoming = _table()
    worn = _give_armor(incoming, deck, P2, "藤甲", turn=1)
    _give(incoming, P1, duel)
    incoming.enter_play(2, P1)
    result = drive(incoming.runtime, incoming.use_duel(P1, duel.id, P2))
    assert result.status == "damaged" and result.damage is not None
    assert (result.damage.requested, result.damage.dealt) == (1, 1)
    assert result.damage.nature is DamageNature.NORMAL and incoming.state.players[P2].health == 3
    assert incoming.state.players[P2].alive and _equipment(incoming, P2) == (int(worn.id),)
    assert _discard(incoming) == (duel.id,) and _decisions(incoming) == []


def test_runner_records_and_replays_armor_invalidated_result_and_real_equipment_move() -> None:
    deck = build_target_deck()
    inert_for_p1, vine = _one(deck, DUEL), _one(deck, "藤甲")
    normal_slash = _red(deck, SLASH)
    peaches = _named(deck, PEACH)
    harmless_for_p1, p2_peach_one, p2_peach_two = _one(deck, WINE), peaches[0], peaches[1]
    leading_ids = {
        card.id
        for card in (
            inert_for_p1,
            vine,
            normal_slash,
            harmless_for_p1,
            p2_peach_one,
            p2_peach_two,
        )
    }
    assert len(leading_ids) == 6
    ordered = (
        inert_for_p1,
        vine,
        normal_slash,
        p2_peach_one,
        harmless_for_p1,
        p2_peach_two,
        *(card for card in deck if card.id not in leading_ids),
    )

    def unexpected(*_args: Any) -> Selection:
        raise AssertionError("armor invalidated Slash must not ask target for an Evade")

    policy = ScriptedPolicy(unexpected)
    actions = (
        PrototypeAction("enter_play", player=P2, turn=1),
        PrototypeAction("use_equip", player=P2, card=vine.id),
        PrototypeAction("enter_play", player=P1, turn=2),
        PrototypeAction("use_slash", player=P1, card=normal_slash.id, target=P2),
    )
    config = PrototypeConfig(
        seed=31,
        game_id="prototype-replay-supported-armor",
        players=2,
        deal=3,
        deck=ordered,
        actions=actions,
    )
    original = run_prototype_game(config, {P1: policy, P2: policy})
    assert [result.status for result in original.results] == ["equipped", "invalidated"]
    assert original.results[1] == BasicUseResult("invalidated", P1, normal_slash.id, (P2,))
    assert original.document.rules_version == PROTOTYPE_RULES_VERSION
    assert original.document.rules_version == "standard_military.basic-use.prototype.v9"
    assert original.document.final_state is not None
    assert original.document.final_state["zones"]["equipment:2"] == [int(vine.id)]
    assert original.document.final_state["zones"]["discard:"] == [int(normal_slash.id)]
    assert original.document.outcome is not None
    assert original.document.outcome["results"][1]["status"] == "invalidated"
    assert original.document.outcome["results"][1]["damage"] is None
    assert original.document.outcome["results"][1]["response_card"] is None
    assert original.document.outcome["results"][1]["bagua_judgment"] is None
    assert original.table.state.players[P2].health == 4
    assert original.table.state.hand(P2) == (p2_peach_one.id, p2_peach_two.id)
    restored = document_from_json(document_to_json(original.document))
    replayed = replay_prototype(restored)
    assert replayed.results == original.results
    assert replayed.table.state.snapshot() == original.document.final_state
    assert _equipment(replayed.table, P2) == (int(vine.id),)
    assert _discard(replayed.table) == (normal_slash.id,)
