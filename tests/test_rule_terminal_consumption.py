"""Terminal closure stops card-consumption follow-up work and later events."""

from __future__ import annotations

from sgs.contracts.trace import EventRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.identity import Victory, VictoryReason, WinningSide
from sgs.rules.standard_military.delayed import INDULGENCE
from sgs.rules.standard_military.identity import identity_victory
from sgs.rules.standard_military.phases import TurnPhaseRules
from sgs.rules.standard_military.tricks import IRON_CHAIN, TrickCardRules
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import drive, enter_play
from tests.test_rule_multi_target_death import KillTargetOnEvent
from tests.test_standard_military_identity_rules import (
    P1,
    P2,
    REBELS,
    _identity_runtime,
)

RECAST_REASON = "standard_military.tricks/recast-Iron-Chain"


def _events(recorder: MemoryRecorder) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


def _assert_no_event_opened_after_victory(recorder: MemoryRecorder) -> None:
    events = _events(recorder)
    victory = next(event for event in events if event.timing == "identity.victory")
    assert not [event for event in events if event.seq > victory.seq]


def test_terminal_victory_during_recast_discard_stops_draw_and_succeeds() -> None:
    runtime, _rules, recorder, ids = _identity_runtime({1: (IRON_CHAIN,)})
    state = runtime.state
    iron_chain = ids[1][0]
    deck_before = state.cards_in(ZoneRef(ZoneKind.DECK))
    runtime.change_health(P1, -4, reason="test setup")
    runtime.triggers = KillTargetOnEvent(
        lambda event: (
            event.timing == "cards_moved" and event.payload.get("reason") == RECAST_REASON
        ),
        P1,
    )
    enter_play(runtime, P1, 1)

    outcome = drive(runtime, TrickCardRules(runtime).recast_iron_chain(P1, iron_chain))

    assert outcome == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == deck_before
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (iron_chain,)
    assert state.hand(P1) == ()
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert "cards_drawn" not in [event.timing for event in _events(recorder)]
    _assert_no_event_opened_after_victory(recorder)
    assert state.invariant_violations() == []


def test_terminal_victory_during_draw_move_skips_draw_fact_event() -> None:
    runtime, rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    deck_before = state.cards_in(ZoneRef(ZoneKind.DECK))
    runtime.change_health(P1, -4, reason="test setup")
    runtime.triggers = KillTargetOnEvent(
        lambda event: (
            event.timing == "cards_moved" and event.payload.get("reason") == "test draw one"
        ),
        P1,
    )
    enter_play(runtime, P2, 1)

    outcome = drive(
        runtime,
        rules.context.draw_with_recycle(P2, 1, reason="test draw one"),
    )

    assert outcome == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert state.hand(P2) == (deck_before[0],)
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == deck_before[1:]
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert "cards_drawn" not in [event.timing for event in _events(recorder)]
    _assert_no_event_opened_after_victory(recorder)
    assert state.invariant_violations() == []


def test_terminal_victory_during_refill_move_stops_before_actual_draw() -> None:
    runtime, rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    state.move_cards(state.cards_in(ZoneRef(ZoneKind.DECK)), ZoneRef(ZoneKind.DISCARD))
    runtime.change_health(P1, -4, reason="test setup")
    runtime.triggers = KillTargetOnEvent(
        lambda event: (
            event.timing == "cards_moved" and event.payload.get("reason") == "弃牌堆洗回牌堆"
        ),
        P1,
    )
    enter_play(runtime, P2, 1)

    outcome = drive(
        runtime,
        rules.context.draw_with_recycle(P2, 1, reason="test refill draw"),
    )

    assert outcome == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert state.hand(P2) == ()
    assert len(state.cards_in(ZoneRef(ZoneKind.DECK))) == len(state.cards)
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert "cards_drawn" not in [event.timing for event in _events(recorder)]
    _assert_no_event_opened_after_victory(recorder)
    assert state.invariant_violations() == []


def test_terminal_victory_during_judgment_refill_stops_before_reveal() -> None:
    runtime, _rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    indulgence = next(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card].name == INDULGENCE
    )
    state.move_cards((indulgence,), ZoneRef(ZoneKind.JUDGE, P1))
    remaining_deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    state.move_cards(remaining_deck, ZoneRef(ZoneKind.DISCARD))
    runtime.change_health(P1, -4, reason="test setup")
    runtime.set_phase_context(1, P1, "judge")
    runtime.triggers = KillTargetOnEvent(
        lambda event: (
            event.timing == "cards_moved" and event.payload.get("reason") == "弃牌堆洗回牌堆"
        ),
        P1,
    )

    outcome = drive(runtime, TurnPhaseRules(runtime).resolve_judge_phase(P1))

    assert outcome == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (indulgence,)
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P1)) == ()
    assert state.judge_placements[indulgence].name == INDULGENCE
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert len(state.cards_in(ZoneRef(ZoneKind.DECK))) == len(remaining_deck)
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert "judgment" not in [event.timing for event in _events(recorder)]
    _assert_no_event_opened_after_victory(recorder)
    assert state.invariant_violations() == []
