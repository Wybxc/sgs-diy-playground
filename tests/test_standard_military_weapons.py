"""Candidate crossbow, Guding Blade and Qinggang Sword effects on the target deck."""

from __future__ import annotations

from typing import Any

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import DamageNature, DamageOutcome
from sgs.rules.domain.cards import is_red
from sgs.rules.standard_military import build_target_deck
from sgs.rules.standard_military.geometry import (
    EquipmentGeometryError,
    EquippedWeapon,
    candidate_attack_range,
    candidate_distance,
    candidate_weapon_names,
    equipped_weapon,
    is_supported_candidate_weapon,
)
from sgs.simulation import (
    PrototypeAction,
    PrototypeConfig,
    replay_prototype,
    run_prototype_game,
)
from sgs.simulation.standard_military_basic_use import (
    EVADE,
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

DUEL = "决斗"


def _equipment(table: Any, player: PlayerId) -> tuple[int, ...]:
    return tuple(int(card) for card in table.state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, player)))


def test_only_crossbow_and_guding_expose_complete_executable_candidate_profiles() -> None:
    assert candidate_weapon_names() == frozenset(
        {"诸葛连弩", "古锭刀", "寒冰剑", "贯石斧", "青釭剑", "麒麟弓", "朱雀羽扇"}
    )
    assert is_supported_candidate_weapon("诸葛连弩")
    assert is_supported_candidate_weapon("古锭刀")
    assert is_supported_candidate_weapon("青釭剑")
    assert is_supported_candidate_weapon("麒麟弓")
    assert is_supported_candidate_weapon("朱雀羽扇")
    assert is_supported_candidate_weapon("寒冰剑")
    assert is_supported_candidate_weapon("贯石斧")
    assert not is_supported_candidate_weapon("青龙偃月刀")
    assert not is_supported_candidate_weapon("八卦阵")

    deck = build_target_deck()
    expected = {
        "诸葛连弩": EquippedWeapon(
            "诸葛连弩",
            1,
            ignores_slash_limit=True,
            empty_hand_slash_bonus=0,
            ignores_target_armor=False,
            discards_mount_on_slash_damage=False,
            changes_normal_slash_to_fire=False,
            prevent_slash_damage_discard_count=0,
            forces_damage_after_evade=False,
        ),
        "古锭刀": EquippedWeapon(
            "古锭刀",
            2,
            ignores_slash_limit=False,
            empty_hand_slash_bonus=1,
            ignores_target_armor=False,
            discards_mount_on_slash_damage=False,
            changes_normal_slash_to_fire=False,
            prevent_slash_damage_discard_count=0,
            forces_damage_after_evade=False,
        ),
        "寒冰剑": EquippedWeapon(
            "寒冰剑",
            2,
            ignores_slash_limit=False,
            empty_hand_slash_bonus=0,
            ignores_target_armor=False,
            discards_mount_on_slash_damage=False,
            changes_normal_slash_to_fire=False,
            prevent_slash_damage_discard_count=2,
            forces_damage_after_evade=False,
        ),
        "贯石斧": EquippedWeapon(
            "贯石斧",
            3,
            ignores_slash_limit=False,
            empty_hand_slash_bonus=0,
            ignores_target_armor=False,
            discards_mount_on_slash_damage=False,
            changes_normal_slash_to_fire=False,
            prevent_slash_damage_discard_count=0,
            forces_damage_after_evade=True,
        ),
        "青釭剑": EquippedWeapon(
            "青釭剑",
            2,
            ignores_slash_limit=False,
            empty_hand_slash_bonus=0,
            ignores_target_armor=True,
            discards_mount_on_slash_damage=False,
            changes_normal_slash_to_fire=False,
            prevent_slash_damage_discard_count=0,
            forces_damage_after_evade=False,
        ),
        "麒麟弓": EquippedWeapon(
            "麒麟弓",
            5,
            ignores_slash_limit=False,
            empty_hand_slash_bonus=0,
            ignores_target_armor=False,
            discards_mount_on_slash_damage=True,
            changes_normal_slash_to_fire=False,
            prevent_slash_damage_discard_count=0,
            forces_damage_after_evade=False,
        ),
        "朱雀羽扇": EquippedWeapon(
            "朱雀羽扇",
            4,
            ignores_slash_limit=False,
            empty_hand_slash_bonus=0,
            ignores_target_armor=False,
            discards_mount_on_slash_damage=False,
            changes_normal_slash_to_fire=True,
            prevent_slash_damage_discard_count=0,
            forces_damage_after_evade=False,
        ),
    }
    for name, profile in expected.items():
        table = _table(players=4)
        assert equipped_weapon(table.state, P1) is None
        weapon = _one(deck, name)
        table.state.move_cards((weapon.id,), ZoneRef(ZoneKind.EQUIPMENT, P1))
        assert equipped_weapon(table.state, P1) == profile
        assert candidate_attack_range(table.state, P1).attack_range == profile.attack_range

    # Printed range remains queryable for every weapon, but only the seven
    # completely modeled effects are executable candidates.
    unsupported = _table(players=4)
    bow = _one(deck, "青龙偃月刀")
    unsupported.state.move_cards((bow.id,), ZoneRef(ZoneKind.EQUIPMENT, P1))
    assert candidate_attack_range(unsupported.state, P1).attack_range == 3
    with pytest.raises(EquipmentGeometryError, match="outside the implemented candidate subset"):
        equipped_weapon(unsupported.state, P1)


def test_use_equip_moves_supported_weapon_to_empty_slot_without_usage_or_chain() -> None:
    deck = build_target_deck()
    crossbow, second_crossbow = _named(deck, "诸葛连弩")
    guding = _one(deck, "古锭刀")
    horse = _one(deck, "赤兔")
    table = _table(players=4)
    _give(table, P1, crossbow, second_crossbow, guding, horse)
    table.enter_play(1, P1)

    result = drive(table.runtime, table.use_equip(P1, crossbow.id))
    assert result == BasicUseResult("equipped", P1, crossbow.id, (P1,))
    assert _equipment(table, P1) == (int(crossbow.id),)
    assert table.state.hand(P1) == (second_crossbow.id, guding.id, horse.id)
    assert _discard(table) == () and _processing(table) == () and _decisions(table) == []
    assert table.runtime.mark(P1, MARK_NAMESPACE, "slash_used_phase_1") == 0
    assert table.runtime.mark(P1, MARK_NAMESPACE, "wine_method1_used_turn_1") == 0

    # One weapon and a mount can coexist, but a second weapon cannot replace
    # the first even when its printed effect is also supported.
    for card in (guding, second_crossbow):
        _assert_rejected_without_change(
            table,
            table.use_equip(P1, card.id),
            "does not implement replacing an occupied weapon equipment slot",
        )
    assert drive(table.runtime, table.use_equip(P1, horse.id)).status == "equipped"
    assert _equipment(table, P1) == (int(crossbow.id), int(horse.id))
    assert table.state.hand(P1) == (second_crossbow.id, guding.id)


def test_crossbow_removes_only_its_owner_slash_limit_within_the_phase() -> None:
    deck = build_target_deck()
    crossbow = _one(deck, "诸葛连弩")
    slashes = _named(deck, SLASH)
    own_slashes, other_slashes = slashes[:3], slashes[3:5]
    table = _table()
    _give(table, P1, crossbow, *own_slashes)
    _give(table, P2, *other_slashes)
    table.enter_play(1, P1)
    assert drive(table.runtime, table.use_equip(P1, crossbow.id)).status == "equipped"

    for expected_health, slash in zip((3, 2, 1), own_slashes, strict=True):
        hit = drive(table.runtime, table.use_slash(P1, slash.id, P2))
        assert hit.status == "damaged" and hit.damage is not None
        assert (hit.damage.requested, hit.damage.dealt) == (1, 1)
        assert hit.damage.nature is DamageNature.NORMAL
        assert table.state.players[P2].health == expected_health
    assert table.runtime.mark(P1, MARK_NAMESPACE, "slash_used_phase_1") == 3
    assert _decisions(table) == [] and _equipment(table, P1) == (int(crossbow.id),)
    assert _discard(table) == tuple(slash.id for slash in own_slashes)

    # On P2's own phase the crossbow in P1's zone grants nothing.
    table.enter_play(2, P2)
    assert drive(table.runtime, table.use_slash(P2, other_slashes[0].id, P1)).status == "damaged"
    _assert_rejected_without_change(
        table,
        table.use_slash(P2, other_slashes[1].id, P1),
        "one Slash use per entered play phase",
    )
    assert table.runtime.mark(P1, MARK_NAMESPACE, "slash_used_phase_1") == 3
    assert table.runtime.mark(P2, MARK_NAMESPACE, "slash_used_phase_2") == 1
    assert table.state.players[P1].health == 3 and table.state.players[P2].health == 1
    assert table.state.hand(P2) == (other_slashes[1].id,)


def test_equipping_crossbow_after_one_slash_relaxes_the_same_phase_limit() -> None:
    deck = build_target_deck()
    crossbow = _one(deck, "诸葛连弩")
    first, second = _named(deck, SLASH)[:2]
    table = _table()
    _give(table, P1, crossbow, first, second)
    table.enter_play(1, P1)

    assert drive(table.runtime, table.use_slash(P1, first.id, P2)).status == "damaged"
    _assert_rejected_without_change(
        table,
        table.use_slash(P1, second.id, P2),
        "one Slash use per entered play phase",
    )
    assert drive(table.runtime, table.use_equip(P1, crossbow.id)).status == "equipped"
    assert table.runtime.mark(P1, MARK_NAMESPACE, "slash_used_phase_1") == 1
    second_hit = drive(table.runtime, table.use_slash(P1, second.id, P2))
    assert second_hit.status == "damaged" and second_hit.damage is not None
    assert second_hit.damage.requested == 1
    assert table.runtime.mark(P1, MARK_NAMESPACE, "slash_used_phase_1") == 2
    assert table.state.players[P2].health == 2
    assert _discard(table) == (first.id, second.id)


@pytest.mark.parametrize(
    ("face", "nature"),
    [
        (SLASH, DamageNature.NORMAL),
        (FIRE_SLASH, DamageNature.FIRE),
        (THUNDER_SLASH, DamageNature.THUNDER),
    ],
)
def test_guding_extends_printed_range_and_boosts_slash_against_handless_target(
    face: str, nature: DamageNature
) -> None:
    deck = build_target_deck()
    guding, slash = _one(deck, "古锭刀"), _one(deck, face)
    table = _table(players=4)
    _give(table, P1, guding, slash)
    table.enter_play(1, P1)
    assert _equipment(table, P1) == ()
    _assert_rejected_without_change(
        table,
        table.use_slash(P1, slash.id, P3),
        "candidate attack range 1 after mount distance and supported printed weapon range",
    )

    assert drive(table.runtime, table.use_equip(P1, guding.id)).status == "equipped"
    assert candidate_distance(table.state, P1, P3).distance == 2
    assert candidate_attack_range(table.state, P1).attack_range == 2
    assert table.state.hand(P3) == ()
    result = drive(table.runtime, table.use_slash(P1, slash.id, P3))
    assert result.status == "damaged" and result.damage is not None
    assert result.damage == DamageOutcome(
        requested=2,
        dealt=2,
        prevented=False,
        nature=nature,
        hp_before=4,
        hp_after_application=2,
        hp_after_resolution=2,
        alive_after_resolution=True,
        hp_reduced=2,
    )
    assert table.state.players[P3].health == 2
    assert _equipment(table, P1) == (int(guding.id),)
    assert _discard(table) == (slash.id,) and _processing(table) == () and _decisions(table) == []


def test_guding_bonus_requires_empty_hand_after_declined_evade_is_retained() -> None:
    def decline(
        _observation: Observation, _request: DecisionRequest, _view: ChoiceView
    ) -> Selection:
        return Selection("none")

    deck = build_target_deck()
    guding = _one(deck, "古锭刀")
    slashes = _named(deck, SLASH)
    peach, evade = _one(deck, PEACH), _one(deck, "闪")

    # A non-Evade hand card does not prevent damage or get discarded; it alone
    # cancels the candidate bonus.
    first_table = _table()
    _give(first_table, P1, guding, slashes[0])
    _give(first_table, P2, peach)
    first_table.enter_play(1, P1)
    assert drive(first_table.runtime, first_table.use_equip(P1, guding.id)).status == "equipped"
    first_hit = drive(first_table.runtime, first_table.use_slash(P1, slashes[0].id, P2))
    assert first_hit.status == "damaged" and first_hit.damage is not None
    assert (first_hit.damage.requested, first_hit.damage.dealt) == (1, 1)
    assert first_table.state.hand(P2) == (peach.id,) and first_table.state.players[P2].health == 3
    assert _decisions(first_table) == []

    # Refusing to play the only Evade keeps that card in hand, so it is still
    # not a handless target when damage is applied; no bonus is granted.
    second_table = _table(decline)
    _give(second_table, P1, guding, slashes[1])
    _give(second_table, P2, evade)
    second_table.enter_play(1, P1)
    assert drive(second_table.runtime, second_table.use_equip(P1, guding.id)).status == "equipped"
    declined = drive(second_table.runtime, second_table.use_slash(P1, slashes[1].id, P2))
    assert declined.status == "damaged" and declined.damage is not None
    assert (declined.damage.requested, declined.damage.dealt) == (1, 1)
    assert second_table.state.hand(P2) == (evade.id,)
    assert second_table.state.players[P2].health == 3
    decisions = _decisions(second_table)
    assert len(decisions) == 1 and decisions[0].accepted
    selected = decisions[0].selected
    assert selected is not None and selected.kind == "none"


def test_guding_adds_one_on_top_of_wine_for_slash_damage() -> None:
    deck = build_target_deck()
    guding, wine, slash = _one(deck, "古锭刀"), _one(deck, WINE), _one(deck, SLASH)
    table = _table()
    _give(table, P1, guding, wine, slash)
    table.enter_play(1, P1)
    assert drive(table.runtime, table.use_equip(P1, guding.id)).status == "equipped"
    assert drive(table.runtime, table.use_wine(P1, wine.id)).status == "wine_armed"

    hit = drive(table.runtime, table.use_slash(P1, slash.id, P2))
    assert hit.status == "damaged" and hit.damage is not None
    assert (hit.damage.requested, hit.damage.dealt, hit.damage.hp_after_resolution) == (3, 3, 1)
    assert hit.damage.nature is DamageNature.NORMAL and table.state.hand(P2) == ()
    assert table.state.players[P2].health == 1
    assert _discard(table) == (wine.id, slash.id) and _equipment(table, P1) == (int(guding.id),)


def test_guding_never_boosts_duel_damage_even_when_target_is_handless() -> None:
    deck = build_target_deck()
    guding, duel = _one(deck, "古锭刀"), _one(deck, DUEL)
    table = _table()
    _give(table, P1, guding, duel)
    table.enter_play(1, P1)
    assert drive(table.runtime, table.use_equip(P1, guding.id)).status == "equipped"
    assert table.state.hand(P2) == ()

    result = drive(table.runtime, table.use_duel(P1, duel.id, P2))
    assert result.status == "damaged" and result.damage is not None
    assert (result.damage.requested, result.damage.dealt) == (1, 1)
    assert result.damage.nature is DamageNature.NORMAL
    assert result.damage.hp_before == 4 and result.damage.hp_after_resolution == 3
    assert table.state.players[P2].alive and table.state.players[P2].health == 3
    assert _discard(table) == (duel.id,) and _decisions(table) == []


def test_guding_range_two_still_yields_to_defensive_mount_until_source_mount_offsets_it() -> None:
    deck = build_target_deck()
    guding, offensive_mount = _one(deck, "古锭刀"), _one(deck, "赤兔")
    defensive_mount = _one(deck, "的卢")
    first, second = _named(deck, SLASH)[:2]
    table = _table(players=4)
    _give(table, P1, guding, offensive_mount, first, second)
    _give(table, P3, defensive_mount)
    table.enter_play(1, P3)
    assert drive(table.runtime, table.use_equip(P3, defensive_mount.id)).status == "equipped"
    table.enter_play(2, P1)
    assert drive(table.runtime, table.use_equip(P1, guding.id)).status == "equipped"

    blocked_distance = candidate_distance(table.state, P1, P3)
    assert (blocked_distance.base_distance, blocked_distance.defensive_delta) == (2, 1)
    assert blocked_distance.distance == 3
    assert candidate_attack_range(table.state, P1).attack_range == 2
    _assert_rejected_without_change(
        table,
        table.use_slash(P1, first.id, P3),
        "candidate attack range 2 after mount distance and supported printed weapon range",
    )

    assert drive(table.runtime, table.use_equip(P1, offensive_mount.id)).status == "equipped"
    assert candidate_distance(table.state, P1, P3).distance == 2
    assert table.state.hand(P3) == ()
    hit = drive(table.runtime, table.use_slash(P1, first.id, P3))
    assert hit.status == "damaged" and hit.damage is not None
    assert (hit.damage.requested, hit.damage.dealt) == (2, 2)
    assert table.state.players[P3].health == 2
    assert _equipment(table, P1) == (int(guding.id), int(offensive_mount.id))
    assert _equipment(table, P3) == (int(defensive_mount.id),)

    # 古锭刀 still permits only one Slash in this entered play phase.
    _assert_rejected_without_change(
        table,
        table.use_slash(P1, second.id, P3),
        "one Slash use per entered play phase",
    )
    assert table.state.hand(P1) == (second.id,)


def test_runner_records_and_replays_supported_crossbow_and_repeated_slashes() -> None:
    deck = build_target_deck()
    crossbow = _one(deck, "诸葛连弩")
    first, second = _named(deck, SLASH)[:2]
    harmless = (_one(deck, DUEL), _one(deck, PEACH), _one(deck, WINE))
    leading_ids = {card.id for card in (crossbow, first, second, *harmless)}
    ordered = (
        crossbow,
        harmless[0],
        first,
        harmless[1],
        second,
        harmless[2],
        *(card for card in deck if card.id not in leading_ids),
    )

    def unexpected(*_args: Any) -> Selection:
        raise AssertionError("repeated Slash against non-Evade hands asks no decision")

    policy = ScriptedPolicy(unexpected)
    actions = (
        PrototypeAction("enter_play", player=P1, turn=1),
        PrototypeAction("use_equip", player=P1, card=crossbow.id),
        PrototypeAction("use_slash", player=P1, card=first.id, target=P2),
        PrototypeAction("use_slash", player=P1, card=second.id, target=P2),
    )
    config = PrototypeConfig(
        seed=29,
        game_id="prototype-replay-supported-crossbow",
        players=2,
        deal=3,
        deck=ordered,
        actions=actions,
    )
    original = run_prototype_game(config, {P1: policy, P2: policy})
    assert [result.status for result in original.results] == ["equipped", "damaged", "damaged"]
    assert [result.card for result in original.results] == [crossbow.id, first.id, second.id]
    assert original.document.rules_version == PROTOTYPE_RULES_VERSION
    assert original.document.rules_version.endswith(".v9")
    assert PROTOTYPE_RULES_VERSION == "standard_military.basic-use.prototype.v9"
    assert original.document.final_state is not None
    assert original.document.final_state["zones"]["equipment:1"] == [int(crossbow.id)]
    assert original.document.final_state["zones"]["hand:1"] == []
    assert original.document.outcome is not None
    assert [item["status"] for item in original.document.outcome["results"]] == [
        "equipped",
        "damaged",
        "damaged",
    ]
    assert original.table.state.players[P2].health == 2
    assert [item["action"] for item in original.document.scenario["actions"]] == [
        "enter_play",
        "use_equip",
        "use_slash",
        "use_slash",
    ]
    restored = document_from_json(document_to_json(original.document))
    replayed = replay_prototype(restored)
    assert replayed.results == original.results
    assert replayed.table.state.snapshot() == original.document.final_state
    assert _equipment(replayed.table, P1) == (int(crossbow.id),)
    assert _discard(replayed.table) == (first.id, second.id)


def test_prototype_qinggang_sword_ignores_target_armor_bagua_and_vine_fire_bonus() -> None:
    deck = build_target_deck()
    qinggang = _one(deck, "青釭剑")
    black_slash = next(card for card in _named(deck, SLASH) if not is_red(card))
    fire_slash = _one(deck, FIRE_SLASH)
    renwang = _one(deck, "仁王盾")
    bagua = _one(deck, "八卦阵")
    vine = _one(deck, "藤甲")

    black_table = _table()
    _give(black_table, P1, qinggang, black_slash)
    black_table.state.move_cards((renwang.id,), ZoneRef(ZoneKind.EQUIPMENT, P2))
    black_table.enter_play(1, P1)
    assert drive(black_table.runtime, black_table.use_equip(P1, qinggang.id)).status == "equipped"
    black_hit = drive(black_table.runtime, black_table.use_slash(P1, black_slash.id, P2))
    assert black_hit.status == "damaged"
    assert black_hit.damage is not None
    assert (black_hit.damage.requested, black_hit.damage.dealt) == (1, 1)
    assert black_table.state.players[P2].health == 3
    assert _decisions(black_table) == []

    bagua_table = _table()
    _give(bagua_table, P1, qinggang, black_slash)
    bagua_table.state.move_cards((bagua.id,), ZoneRef(ZoneKind.EQUIPMENT, P2))
    bagua_table.enter_play(1, P1)
    assert drive(bagua_table.runtime, bagua_table.use_equip(P1, qinggang.id)).status == "equipped"
    bagua_hit = drive(bagua_table.runtime, bagua_table.use_slash(P1, black_slash.id, P2))
    assert bagua_hit.status == "damaged" and bagua_hit.bagua_judgment is None
    assert bagua_table.state.players[P2].health == 3
    assert _decisions(bagua_table) == []

    vine_table = _table()
    _give(vine_table, P1, qinggang, fire_slash)
    vine_table.state.move_cards((vine.id,), ZoneRef(ZoneKind.EQUIPMENT, P2))
    vine_table.enter_play(1, P1)
    assert drive(vine_table.runtime, vine_table.use_equip(P1, qinggang.id)).status == "equipped"
    vine_hit = drive(vine_table.runtime, vine_table.use_slash(P1, fire_slash.id, P2))
    assert vine_hit.status == "damaged" and vine_hit.damage is not None
    assert (vine_hit.damage.requested, vine_hit.damage.dealt) == (1, 1)
    assert vine_hit.damage.nature is DamageNature.FIRE
    assert vine_table.state.players[P2].health == 3


def test_prototype_qilin_bow_offers_optional_target_mount_discard_after_damage() -> None:
    deck = build_target_deck()
    qilin = _one(deck, "麒麟弓")
    slash = _one(deck, SLASH)
    mount = _one(deck, "赤兔")
    seen: list[str] = []

    def choose_mount(
        observation: Observation, request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        del observation
        assert request.context.reason == "standard_military.prototype/qilin_bow"
        assert choice.kind == "options"
        assert [option.label for option in choice.options] == ["发动麒麟弓", "不发动"]
        seen.append(request.context.reason)
        return pick(choice.options[0].handle)

    table = _table(choose_mount)
    _give(table, P1, qilin, slash)
    table.state.move_cards((mount.id,), ZoneRef(ZoneKind.EQUIPMENT, P2))
    table.enter_play(1, P1)
    assert drive(table.runtime, table.use_equip(P1, qilin.id)).status == "equipped"

    outcome = drive(table.runtime, table.use_slash(P1, slash.id, P2))

    assert outcome.status == "damaged" and outcome.damage is not None
    assert (outcome.damage.requested, outcome.damage.dealt) == (1, 1)
    assert outcome.discarded_mount == mount.id
    assert table.state.players[P2].health == 3
    assert _equipment(table, P2) == ()
    assert _discard(table) == (mount.id, slash.id)
    assert seen == ["standard_military.prototype/qilin_bow"]


def test_prototype_zhuque_fan_changes_normal_slash_to_fire_against_vine_armor() -> None:
    deck = build_target_deck()
    fan = _one(deck, "朱雀羽扇")
    slash = _one(deck, SLASH)
    vine = _one(deck, "藤甲")
    seen: list[str] = []

    def choose_fan(
        observation: Observation, request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        del observation
        assert request.context.reason == "standard_military.prototype/zhuque_fan"
        assert choice.kind == "options"
        assert [option.label for option in choice.options] == ["发动朱雀羽扇", "不发动"]
        seen.append(request.context.reason)
        return pick(choice.options[0].handle)

    table = _table(choose_fan)
    _give(table, P1, fan, slash)
    table.state.move_cards((vine.id,), ZoneRef(ZoneKind.EQUIPMENT, P2))
    table.enter_play(1, P1)
    assert drive(table.runtime, table.use_equip(P1, fan.id)).status == "equipped"

    outcome = drive(table.runtime, table.use_slash(P1, slash.id, P2))

    assert outcome.status == "damaged" and outcome.damage is not None
    assert outcome.nature_changed_by == "朱雀羽扇"
    assert (outcome.damage.requested, outcome.damage.dealt) == (2, 2)
    assert outcome.damage.nature is DamageNature.FIRE
    assert table.state.players[P2].health == 2
    assert _discard(table) == (slash.id,)
    assert seen == ["standard_military.prototype/zhuque_fan"]


def test_prototype_hanbing_sword_prevents_damage_and_discards_two_target_cards() -> None:
    deck = build_target_deck()
    hanbing = _one(deck, "寒冰剑")
    slash = _one(deck, SLASH)
    first_target_card = _one(deck, PEACH)
    second_target_card = _one(deck, WINE)
    seen: list[str] = []

    def choose_hanbing(
        observation: Observation, request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        del observation
        reason = request.context.reason
        seen.append(reason)
        assert choice.kind == "options"
        if reason == "standard_military.prototype/hanbing_sword":
            assert [option.label for option in choice.options] == ["发动寒冰剑", "不发动"]
            return pick(choice.options[0].handle)
        assert reason == "standard_military.prototype/hanbing_sword_choice"
        assert all(option.label == "目标的一张暗置手牌" for option in choice.options)
        return pick(choice.options[0].handle)

    table = _table(choose_hanbing)
    _give(table, P1, hanbing, slash)
    _give(table, P2, first_target_card, second_target_card)
    table.enter_play(1, P1)
    assert drive(table.runtime, table.use_equip(P1, hanbing.id)).status == "equipped"

    outcome = drive(table.runtime, table.use_slash(P1, slash.id, P2))

    assert outcome.status == "prevented"
    assert outcome.damage is None and outcome.prevented_by == "寒冰剑"
    assert outcome.discarded_cards == (first_target_card.id, second_target_card.id)
    assert table.state.players[P2].health == 4
    assert table.state.hand(P2) == ()
    assert _discard(table) == (first_target_card.id, second_target_card.id, slash.id)
    assert seen == [
        "standard_military.prototype/hanbing_sword",
        "standard_military.prototype/hanbing_sword_choice",
        "standard_military.prototype/hanbing_sword_choice",
    ]


def test_prototype_guan_shi_axe_forces_damage_after_physical_evade() -> None:
    deck = build_target_deck()
    axe = _one(deck, "贯石斧")
    slash = _one(deck, SLASH)
    peach = _one(deck, PEACH)
    wine = _one(deck, WINE)
    evade = _one(deck, EVADE)
    seen: list[str] = []

    def answer(observation: Observation, request: DecisionRequest, choice: ChoiceView) -> Selection:
        del observation
        reason = request.context.reason
        seen.append(reason)
        if reason == "standard_military.prototype/evade":
            assert choice.kind == "optional"
            inner = choice.children[0]
            assert inner.kind == "options"
            return Selection("some", items=(pick(inner.options[0].handle),))
        if reason == "standard_military.prototype/guan_shi_axe":
            assert choice.kind == "options"
            assert [option.label for option in choice.options] == ["发动贯石斧", "不发动"]
            return pick(choice.options[0].handle)
        assert reason == "standard_military.prototype/guan_shi_axe_choice"
        assert choice.kind == "subset"
        return Selection(
            "list",
            items=(pick(choice.options[0].handle), pick(choice.options[1].handle)),
        )

    table = _table(answer)
    _give(table, P1, axe, slash, peach, wine)
    _give(table, P2, evade)
    table.enter_play(1, P1)
    assert drive(table.runtime, table.use_equip(P1, axe.id)).status == "equipped"

    outcome = drive(table.runtime, table.use_slash(P1, slash.id, P2))

    assert outcome.status == "damaged" and outcome.damage is not None
    assert (outcome.damage.requested, outcome.damage.dealt) == (1, 1)
    assert outcome.response_card == evade.id
    assert outcome.forced_by == "贯石斧"
    assert outcome.discarded_cards == (peach.id, wine.id)
    assert table.state.players[P2].health == 3
    assert _discard(table) == (evade.id, peach.id, wine.id, slash.id)
    assert seen == [
        "standard_military.prototype/evade",
        "standard_military.prototype/guan_shi_axe",
        "standard_military.prototype/guan_shi_axe_choice",
    ]
