"""Production rule-layer tests for using physical 八卦阵 into an empty slot."""

from __future__ import annotations

import pytest

from sgs.contracts.ids import CardId, PlayerId, ResolutionId
from sgs.contracts.trace import EventRecord, StateRecord, apply_operations
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import CardOperation, Resolution
from sgs.rules.standard_military.armor import equipped_bagua_card
from sgs.rules.standard_military.equipment import (
    BAGUA,
    GUDINGDAO,
    QINGGANG,
    ZHUGE_CROSSBOW,
    EquipmentCardRules,
    EquipmentRuleViolation,
    EquipUseStatus,
)
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime

P1, P2 = PlayerId(1), PlayerId(2)
PEACH = "桃"


def _runtime(
    hands: dict[int, tuple[str, ...]], *, seats: tuple[int, ...] = (1, 2)
) -> tuple[
    GameRuntime,
    EquipmentCardRules,
    MemoryRecorder,
    dict[int, list[CardId]],
]:
    runtime, _basic, recorder, ids = _basic_runtime(hands, seats=seats)
    return runtime, EquipmentCardRules(runtime), recorder, ids


def test_use_equip_moves_bagua_into_empty_slot_with_use_identity_and_frames() -> None:
    runtime, rules, recorder, ids = _runtime({1: (BAGUA, PEACH)})
    state = runtime.state
    bagua, peach = ids[1]
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_equip(P1, bagua))

    assert outcome.status is EquipUseStatus.EQUIPPED
    assert outcome.user == P1 and outcome.equipped == bagua
    assert outcome.replaced is None
    assert outcome.committed.logical.name == BAGUA
    assert outcome.committed.logical.operation is CardOperation.USE
    assert outcome.committed.logical.materials == (bagua,)
    assert not outcome.committed.logical.virtual
    assert state.hand(P1) == (peach,)
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == (bagua,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert state.invariant_violations() == []
    assert equipped_bagua_card(state, P1) == bagua
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    assert [event.timing for event in events] == [
        "cards_moved",
        "card_committed",
        "card_use.opened",
        "card.target",
        "cards_moved",
    ]
    assert events[1].actor == P1 and events[1].source_card == bagua
    assert outcome.use.user == P1 and outcome.use.targets == (P1,)
    assert outcome.use.resolution == ResolutionId(1)
    assert outcome.effects[0].target == P1
    assert outcome.effects[0].resolution == ResolutionId(2)
    resolutions = rules.context.resolutions
    assert resolutions.stack == ()
    assert resolutions.lineage(ResolutionId(2)) == (
        Resolution(ResolutionId(1), "card_use", None),
        Resolution(ResolutionId(2), "card_effect", ResolutionId(1)),
    )


_EQUIP_ILLEGAL_CASES = [
    ("wrong-phase", "own entered play phase"),
    ("wrong-player", "own entered play phase"),
    ("wrong-hand", "not in the user's hand"),
    ("wrong-face", "does not accept the physical card face"),
    ("unknown-card", "unknown physical card"),
    ("dead-user", "only a living player with positive health may use a card"),
]


@pytest.mark.parametrize(("method", "message"), _EQUIP_ILLEGAL_CASES)
def test_illegal_use_equip_requests_are_rejected_before_movement_and_leave_no_records(
    method: str, message: str
) -> None:
    runtime, rules, recorder, ids = _runtime({1: (BAGUA, PEACH), 2: (PEACH,)})
    state = runtime.state
    bagua, peach = ids[1]
    equipped_before: tuple[CardId, ...] = ()
    enter_play(runtime, 1, 1)
    if method == "wrong-phase":
        state.current_phase = "discard"
        program = rules.use_equip(P1, bagua)
    elif method == "wrong-player":
        program = rules.use_equip(P2, ids[2][0])
    elif method == "wrong-hand":
        program = rules.use_equip(P1, ids[2][0])
    elif method == "wrong-face":
        program = rules.use_equip(P1, peach)
    elif method == "unknown-card":
        program = rules.use_equip(P1, CardId(999))
    elif method == "dead-user":
        state.players[P1].alive = False
        program = rules.use_equip(P1, bagua)
    else:
        program = rules.use_equip(P1, bagua)
    before = state.snapshot()
    initial_records = len(recorder.records)
    with pytest.raises(EquipmentRuleViolation, match=message):
        drive(runtime, program)
    assert state.snapshot() == before and len(recorder.records) == initial_records
    assert state.hand(P1) == (bagua, peach)
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == equipped_before
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()


@pytest.mark.parametrize("weapon", [GUDINGDAO, QINGGANG, ZHUGE_CROSSBOW])
def test_use_equip_accepts_supported_weapon_into_empty_weapon_slot(weapon: str) -> None:
    runtime, rules, recorder, ids = _runtime({1: (weapon, PEACH)})
    state = runtime.state
    card, peach = ids[1]
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_equip(P1, card))

    assert outcome.status is EquipUseStatus.EQUIPPED
    assert outcome.committed.logical.name == weapon
    assert outcome.equipped == card
    assert state.hand(P1) == (peach,)
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == (card,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert [record for record in recorder.records if isinstance(record, EventRecord)]


def test_use_equip_allows_supported_armor_and_weapon_in_separate_slots() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (BAGUA, GUDINGDAO)})
    state = runtime.state
    bagua, gudingdao = ids[1]
    enter_play(runtime, 1, 1)

    first = drive(runtime, rules.use_equip(P1, bagua))
    second = drive(runtime, rules.use_equip(P1, gudingdao))

    assert first.equipped == bagua and second.equipped == gudingdao
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == (bagua, gudingdao)
    assert state.hand(P1) == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()


def test_use_equip_replaces_weapon_in_occupied_slot_and_discards_old_card() -> None:
    runtime, rules, recorder, ids = _runtime({1: (GUDINGDAO, ZHUGE_CROSSBOW)})
    state = runtime.state
    gudingdao, crossbow = ids[1]
    state.move_cards((gudingdao,), ZoneRef(ZoneKind.EQUIPMENT, P1))
    enter_play(runtime, 1, 1)

    snapshot = state.snapshot()
    start = len(recorder.records)
    outcome = drive(runtime, rules.use_equip(P1, crossbow))

    assert outcome.status is EquipUseStatus.EQUIPPED
    assert outcome.equipped == crossbow and outcome.replaced == gudingdao
    assert state.hand(P1) == ()
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == (crossbow,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (gudingdao,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    assert [event.timing for event in events] == [
        "cards_moved",
        "card_committed",
        "card_use.opened",
        "card.target",
        "cards_moved",
    ]
    [old, new] = events[-1].payload["moves"]
    assert (old["card"], old["from_kind"], old["to_kind"]) == (gudingdao, "equipment", "discard")
    assert (new["card"], new["from_kind"], new["to_kind"]) == (crossbow, "processing", "equipment")
    assert events[-1].targets == (P1,)
    # sn=117: two destinations in one movement, no replay state with an empty slot.
    for record in sorted(recorder.records[start:], key=lambda r: r.seq):
        if isinstance(record, StateRecord):
            apply_operations(snapshot, record.operations)
            zones = snapshot["zones"]
            assert zones["equipment:1"] in ([gudingdao], [crossbow])
            assert (gudingdao in zones["discard:"]) == (crossbow in zones["equipment:1"])
    assert snapshot == state.snapshot()


def test_use_equip_replacement_preserves_other_equipment_slots() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (GUDINGDAO, ZHUGE_CROSSBOW, BAGUA)})
    state = runtime.state
    gudingdao, crossbow, bagua = ids[1]
    enter_play(runtime, 1, 1)
    drive(runtime, rules.use_equip(P1, bagua))
    drive(runtime, rules.use_equip(P1, gudingdao))

    outcome = drive(runtime, rules.use_equip(P1, crossbow))

    assert outcome.replaced == gudingdao
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == (bagua, crossbow)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (gudingdao,)
    assert state.hand(P1) == ()
