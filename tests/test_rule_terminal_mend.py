"""Terminal closure stops fixture Peach-domain follow-up work and events."""

from __future__ import annotations

from sgs.contracts.trace import EventRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain.context_profiles import wrap_runtime_context
from sgs.rules.domain.recovery import use_mend
from sgs.rules.identity import Victory, VictoryReason, WinningSide
from sgs.rules.standard_military.identity import identity_victory
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import drive, enter_play
from tests.test_rule_multi_target_death import KillTargetOnEvent
from tests.test_standard_military_identity_rules import (
    P1,
    REBELS,
    _identity_runtime,
)

PEACH = "桃"
MEND_REASON = "测试救援"
MOVE_REASON = f"{MEND_REASON}：使用【桃】"


def _events(recorder: MemoryRecorder) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


def _assert_no_event_opened_after_victory(recorder: MemoryRecorder) -> None:
    events = _events(recorder)
    victory = next(event for event in events if event.timing == "identity.victory")
    assert not [event for event in events if event.seq > victory.seq]


def test_terminal_during_mend_material_move_stops_card_used_and_discard() -> None:
    runtime, _rules, recorder, ids = _identity_runtime({1: (PEACH,)})
    state = runtime.state
    peach = ids[1][0]
    runtime.change_health(P1, -1, reason="test setup")
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "cards_moved" and event.payload.get("reason") == MOVE_REASON,
        P1,
    )
    enter_play(runtime, P1, 1)
    context = wrap_runtime_context(runtime)

    result = drive(runtime, use_mend(context, P1, P1, (peach,), reason=MEND_REASON))

    assert result == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (peach,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert state.players[P1].health == 0 and not state.players[P1].alive
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert "card_used" not in [event.timing for event in _events(recorder)]
    _assert_no_event_opened_after_victory(recorder)
    assert state.invariant_violations() == []


def test_terminal_during_mend_healed_vector_preserves_recovery_and_processing_card() -> None:
    runtime, _rules, recorder, ids = _identity_runtime({1: (PEACH,)})
    state = runtime.state
    peach = ids[1][0]
    runtime.change_health(P1, -2, reason="test setup")
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "healed" and event.targets == (P1,),
        P1,
    )
    enter_play(runtime, P1, 1)
    context = wrap_runtime_context(runtime)

    result = drive(runtime, use_mend(context, P1, P1, (peach,), reason=MEND_REASON))

    assert result == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (peach,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert not state.players[P1].alive
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert "healed" in [event.timing for event in _events(recorder)]
    _assert_no_event_opened_after_victory(recorder)
    assert state.invariant_violations() == []
