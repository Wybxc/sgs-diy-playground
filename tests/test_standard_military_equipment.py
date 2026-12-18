"""Production rule-layer tests for using physical 八卦阵 into an empty slot."""

from __future__ import annotations

import pytest

from sgs.contracts.ids import CardId, PlayerId, ResolutionId
from sgs.contracts.trace import EventRecord
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import CardOperation, Resolution
from sgs.rules.standard_military.armor import equipped_bagua_card
from sgs.rules.standard_military.equipment import (
    BAGUA,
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
    ("occupied-slot", "does not implement equipment replacement"),
    ("dead-user", "only a living player with positive health may use a card"),
]


@pytest.mark.parametrize(("method", "message"), _EQUIP_ILLEGAL_CASES)
def test_illegal_use_equip_requests_are_rejected_before_movement_and_leave_no_records(
    method: str, message: str
) -> None:
    runtime, rules, recorder, ids = _runtime({1: (BAGUA, PEACH), 2: (PEACH,)})
    state = runtime.state
    bagua, peach = ids[1]
    if method == "occupied-slot":
        second = next(
            card
            for card in state.cards_in(ZoneRef(ZoneKind.DECK))
            if state.cards[card].name == BAGUA
        )
        state.move_cards((second,), ZoneRef(ZoneKind.EQUIPMENT, P1))
        equipped_before = state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1))
    else:
        equipped_before = ()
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
