"""Candidate printed equipment geometry from normalized manifests, not frozen rules."""

from __future__ import annotations

import pytest

from sgs.contracts.ids import PlayerId
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.standard_military import build_target_deck
from sgs.rules.standard_military.geometry import (
    AttackRangeBreakdown,
    DistanceBreakdown,
    EquipmentGeometryError,
    candidate_attack_range,
    candidate_distance,
    candidate_mount_names,
    equipped_mounts,
    is_candidate_mount,
    printed_mount_kind,
)
from tests.test_standard_military_basic_use import P1, P2, P3, P4, _one, _table

P5 = PlayerId(5)
OFFENSIVE = {"赤兔": -1, "大宛": -1, "紫骍": -1}
DEFENSIVE = {"的卢": 1, "绝影": 1, "爪黄飞电": 1, "骅骝": 1}
WEAPONS = {
    "诸葛连弩": 1,
    "雌雄双股剑": 2,
    "青釭剑": 2,
    "寒冰剑": 2,
    "青龙偃月刀": 3,
    "丈八蛇矛": 3,
    "贯石斧": 3,
    "方天画戟": 4,
    "麒麟弓": 5,
    "古锭刀": 2,
    "朱雀羽扇": 4,
}


def _move_to_equipment(state: GameState, player: PlayerId, name: str) -> None:
    card = _one(build_target_deck(), name)
    state.move_cards((card.id,), ZoneRef(ZoneKind.EQUIPMENT, player))


@pytest.mark.parametrize(
    ("name", "kind", "delta"),
    [
        *((name, "offensive_mount", delta) for name, delta in OFFENSIVE.items()),
        *((name, "defensive_mount", delta) for name, delta in DEFENSIVE.items()),
    ],
)
def test_mount_catalog_and_equipment_read_cover_all_seven_real_mount_names(
    name: str, kind: str, delta: int
) -> None:
    table = _table(players=4)
    assert candidate_mount_names() == frozenset(OFFENSIVE) | frozenset(DEFENSIVE)
    assert is_candidate_mount(name) and printed_mount_kind(name) == kind
    assert not is_candidate_mount("麒麟弓") and printed_mount_kind("麒麟弓") is None
    assert equipped_mounts(table.state, P1) == ()
    _move_to_equipment(table.state, P1, name)
    [mount] = equipped_mounts(table.state, P1)
    assert (mount.name, mount.kind, mount.distance_delta) == (name, kind, delta)


def test_directed_base_distance_and_offensive_mount_only_reduce_outgoing_distance() -> None:
    table = _table(players=4)
    state = table.state
    plain = candidate_distance(state, P1, P2)
    assert (plain.base_distance, plain.distance, plain.floored) == (1, 1, False)
    assert (plain.offensive_mount, plain.offensive_delta) == (None, 0)
    assert (plain.defensive_mount, plain.defensive_delta) == (None, 0)
    assert candidate_distance(state, P1, P3).distance == 2
    assert candidate_distance(state, P1, P4).distance == 1
    same = candidate_distance(state, P1, P1)
    assert (same.base_distance, same.distance, same.floored) == (0, 0, False)

    _move_to_equipment(state, P1, "赤兔")
    across = candidate_distance(state, P1, P3)
    assert across == DistanceBreakdown(
        source=P1,
        target=P3,
        living_seats=(P1, P2, P3, P4),
        base_distance=2,
        offensive_mount="赤兔",
        offensive_delta=-1,
        defensive_mount=None,
        defensive_delta=0,
        raw_distance=1,
        distance=1,
        floored=False,
    )
    adjacent = candidate_distance(state, P1, P2)
    assert (adjacent.base_distance, adjacent.raw_distance, adjacent.distance, adjacent.floored) == (
        1,
        0,
        1,
        True,
    )
    # P1's offensive mount does not affect arrows pointing toward P1.
    back = candidate_distance(state, P3, P1)
    assert (back.base_distance, back.offensive_mount, back.defensive_mount, back.distance) == (
        2,
        None,
        None,
        2,
    )
    assert candidate_distance(state, P2, P1).distance == 1
    assert candidate_distance(state, P1, P1).distance == 0


def test_defensive_mount_only_increases_incoming_distance_and_same_owner_may_have_both() -> None:
    table = _table(players=4)
    state = table.state
    _move_to_equipment(state, P3, "的卢")
    incoming = candidate_distance(state, P1, P3)
    assert (incoming.base_distance, incoming.raw_distance, incoming.distance, incoming.floored) == (
        2,
        3,
        3,
        False,
    )
    assert (incoming.defensive_mount, incoming.defensive_delta) == ("的卢", 1)
    assert incoming.offensive_mount is None
    outgoing = candidate_distance(state, P3, P1)
    assert (outgoing.base_distance, outgoing.offensive_mount, outgoing.defensive_mount) == (
        2,
        None,
        None,
    )
    assert outgoing.distance == 2
    adjacent_in = candidate_distance(state, P2, P3)
    assert (adjacent_in.base_distance, adjacent_in.raw_distance, adjacent_in.distance) == (1, 2, 2)

    _move_to_equipment(state, P3, "赤兔")
    assert [(mount.kind, mount.name) for mount in equipped_mounts(state, P3)] == [
        ("offensive_mount", "赤兔"),
        ("defensive_mount", "的卢"),
    ]
    outgoing_now = candidate_distance(state, P3, P1)
    assert (
        outgoing_now.base_distance,
        outgoing_now.offensive_delta,
        outgoing_now.defensive_delta,
    ) == (
        2,
        -1,
        0,
    )
    assert outgoing_now.distance == 1
    # P3's own defensive mount never increases its outgoing distance; only its
    # target's defensive mount would do so.
    assert candidate_distance(state, P2, P3).raw_distance == 2
    # Incoming to P3 from adjacent P4 is base one plus its defensive +1, not
    # offset by P3's own offensive mount (which only helps P3's outgoing arrows).
    assert candidate_distance(state, P4, P3).distance == 2

    # Source-owned offensive and target-owned defensive mounts both apply in
    # the same directed query; P3's own offensive mount is still not a bonus
    # for P2's incoming attack.
    _move_to_equipment(state, P2, "大宛")
    combined = candidate_distance(state, P2, P3)
    assert (
        combined.base_distance,
        combined.offensive_mount,
        combined.offensive_delta,
        combined.defensive_mount,
        combined.defensive_delta,
        combined.raw_distance,
        combined.distance,
        combined.floored,
    ) == (1, "大宛", -1, "的卢", 1, 1, 1, False)


def test_dead_seats_are_skipped_and_recognized_non_mount_equipment_is_geometry_inert() -> None:
    table = _table(players=4)
    state = table.state
    _move_to_equipment(state, P1, "仁王盾")
    _move_to_equipment(state, P2, "藤甲")
    _move_to_equipment(state, P3, "木牛流马")
    assert candidate_distance(state, P1, P3).distance == 2
    state.players[P2].alive = False
    skipped = candidate_distance(state, P1, P3)
    assert skipped.living_seats == (P1, P3, P4)
    assert (skipped.base_distance, skipped.raw_distance, skipped.distance) == (1, 1, 1)
    with pytest.raises(EquipmentGeometryError, match="dead player"):
        candidate_distance(state, P1, P2)
    with pytest.raises(EquipmentGeometryError, match="known living player"):
        candidate_attack_range(state, P2)
    with pytest.raises(EquipmentGeometryError, match="unknown player"):
        candidate_distance(state, P1, P5)
    with pytest.raises(EquipmentGeometryError, match="known living player"):
        candidate_attack_range(state, P5)


@pytest.mark.parametrize(("name", "expected"), list(WEAPONS.items()))
def test_printed_weapon_attack_range_is_available_as_candidate_geometry_only(
    name: str, expected: int
) -> None:
    table = _table(players=4)
    state = table.state
    assert candidate_attack_range(state, P1) == AttackRangeBreakdown(P1, None, 1, 1)
    _move_to_equipment(state, P1, name)
    _move_to_equipment(state, P1, "赤兔")
    _move_to_equipment(state, P1, "的卢")
    _move_to_equipment(state, P1, "八卦阵")
    assert candidate_attack_range(state, P1) == AttackRangeBreakdown(P1, name, 1, expected)
    # P1's own offensive mount helps its outgoing distance; its own defensive
    # mount helps only incoming distances from other seats.
    assert candidate_distance(state, P1, P3).distance == 1
    assert candidate_distance(state, P2, P1).distance == 2


def test_geometry_rejects_unknown_ambiguous_or_malformed_equipment_state() -> None:
    table = _table(players=4)
    state = table.state
    _move_to_equipment(state, P1, "赤兔")
    _move_to_equipment(state, P1, "大宛")
    with pytest.raises(EquipmentGeometryError, match="multiple offensive_mount"):
        candidate_distance(state, P1, P3)
    with pytest.raises(EquipmentGeometryError, match="multiple offensive_mount"):
        equipped_mounts(state, P1)
    state.move_cards((_one(build_target_deck(), "赤兔").id,), ZoneRef(ZoneKind.DECK))
    state.move_cards((_one(build_target_deck(), "的卢").id,), ZoneRef(ZoneKind.EQUIPMENT, P1))
    state.move_cards((_one(build_target_deck(), "绝影").id,), ZoneRef(ZoneKind.EQUIPMENT, P1))
    with pytest.raises(EquipmentGeometryError, match="multiple defensive_mount"):
        candidate_distance(state, P1, P3)

    other = _table(players=4)
    other.state.move_cards(
        (_one(build_target_deck(), "麒麟弓").id,), ZoneRef(ZoneKind.EQUIPMENT, P1)
    )
    other.state.move_cards(
        (_one(build_target_deck(), "诸葛连弩").id,), ZoneRef(ZoneKind.EQUIPMENT, P1)
    )
    with pytest.raises(EquipmentGeometryError, match="multiple weapon"):
        candidate_attack_range(other.state, P1)

    odd = _table(players=4)
    slash = _one(build_target_deck(), "杀")
    odd.state.move_cards((slash.id,), ZoneRef(ZoneKind.EQUIPMENT, P1))
    with pytest.raises(EquipmentGeometryError, match="unknown equipment"):
        equipped_mounts(odd.state, P1)
    with pytest.raises(EquipmentGeometryError, match="unknown equipment"):
        candidate_attack_range(odd.state, P1)

    duplicate_seats = _table(players=4)
    duplicate_seats.state.players[P3].seat = duplicate_seats.state.players[P2].seat
    with pytest.raises(EquipmentGeometryError, match="distinct seats"):
        candidate_distance(duplicate_seats.state, P1, P3)
