"""Terminal closure during 五谷丰登 preparation does not report a completed harvest."""

from __future__ import annotations

from sgs.contracts.trace import EventRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.identity import Victory, VictoryReason, WinningSide
from sgs.rules.standard_military.identity import identity_victory
from sgs.rules.standard_military.tricks import HARVEST, TrickCardRules, TrickUseStatus
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import drive, enter_play
from tests.test_rule_multi_target_death import KillTargetOnEvent
from tests.test_standard_military_identity_rules import (
    P1,
    REBELS,
    _identity_runtime,
)

REVEAL_REASON = "standard_military.tricks/Harvest reveals top cards"
REFILL_REASON = "弃牌堆洗回牌堆"


def _events(recorder: MemoryRecorder) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


def _assert_no_event_opened_after_victory(recorder: MemoryRecorder) -> None:
    events = _events(recorder)
    victory = next(event for event in events if event.timing == "identity.victory")
    assert not [event for event in events if event.seq > victory.seq]


def _victory() -> Victory:
    return Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )


def test_terminal_victory_during_harvest_refill_reports_unavailable_and_no_reveal() -> None:
    runtime, _rules, recorder, ids = _identity_runtime({1: (HARVEST,)})
    state = runtime.state
    harvest = ids[1][0]
    state.move_cards(state.cards_in(ZoneRef(ZoneKind.DECK)), ZoneRef(ZoneKind.DISCARD))
    runtime.change_health(P1, -4, reason="test setup")
    runtime.triggers = KillTargetOnEvent(
        lambda event: (
            event.timing == "cards_moved" and event.payload.get("reason") == REFILL_REASON
        ),
        P1,
    )
    enter_play(runtime, P1, 1)

    outcome = drive(runtime, TrickCardRules(runtime).use_harvest(P1, harvest))

    assert outcome.status is TrickUseStatus.UNAVAILABLE
    assert outcome.revealed == () and outcome.results == () and outcome.effects == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert len(state.cards_in(ZoneRef(ZoneKind.DECK))) == len(state.cards) - 1
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (harvest,)
    assert identity_victory(runtime) == _victory()
    _assert_no_event_opened_after_victory(recorder)
    assert state.invariant_violations() == []


def test_terminal_victory_during_harvest_reveal_move_preserves_moved_cards_only() -> None:
    runtime, _rules, recorder, ids = _identity_runtime({1: (HARVEST,)})
    state = runtime.state
    harvest = ids[1][0]
    deck_before = state.cards_in(ZoneRef(ZoneKind.DECK))
    expected_revealed = deck_before[:8]
    runtime.change_health(P1, -4, reason="test setup")
    runtime.triggers = KillTargetOnEvent(
        lambda event: (
            event.timing == "cards_moved" and event.payload.get("reason") == REVEAL_REASON
        ),
        P1,
    )
    enter_play(runtime, P1, 1)

    outcome = drive(runtime, TrickCardRules(runtime).use_harvest(P1, harvest))

    assert outcome.status is TrickUseStatus.UNAVAILABLE
    assert outcome.revealed == expected_revealed
    assert outcome.results == () and outcome.effects == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (harvest, *expected_revealed)
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == deck_before[8:]
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert identity_victory(runtime) == _victory()
    _assert_no_event_opened_after_victory(recorder)
    assert state.invariant_violations() == []
