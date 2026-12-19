"""Dead players get no delayed-trick skip work or phase.skipped events."""

from __future__ import annotations

from typing import Any

from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.trace import EventRecord
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.standard_military.delayed import INDULGENCE, LIGHTNING
from sgs.rules.standard_military.identity import identity_victory
from sgs.rules.standard_military.loop import PHASE_END_EVENT, PHASE_SKIPPED_EVENT, run_game
from sgs.rules.standard_military.phases import TURN_PHASES, TurnPhaseRules
from tests.helpers import drive
from tests.test_rule_multi_target_death import KillTargetOnEvent
from tests.test_standard_military_identity_rules import (
    P1,
    P4,
    P5,
    P6,
    P7,
    P8,
    _identity_runtime,
)

P2, P3 = PlayerId(2), PlayerId(3)
SEAT_ORDER = (P4, P5, P6, P7, P8, P1, P2, P3)
INDULGENCE_DISCARD_REASON = "standard_military.delayed/Indulgence settled to discard"


def _events(recorder: Any) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


def _deck_card(state: GameState, name: str) -> CardId:
    return next(
        card for card in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[card].name == name
    )


def _top_matching(state: GameState, predicate: Any) -> CardId:
    return next(
        card for card in state.cards_in(ZoneRef(ZoneKind.DECK)) if predicate(state.cards[card])
    )


def _set_top(state: GameState, *cards: CardId) -> None:
    deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    assert all(card in deck for card in cards)
    state.move_cards(cards, ZoneRef(ZoneKind.DISCARD))
    state.move_cards(cards, ZoneRef(ZoneKind.DECK), placement="top")


def _judge_phase_runtime() -> tuple[Any, Any, Any]:
    runtime, _rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    scheduler = TurnScheduler(
        TURN_PHASES,
        SEAT_ORDER,
        lambda player: state.players[player].alive,
    )
    runtime.scheduler = scheduler
    prepare = scheduler.next_phase()
    assert prepare is not None and prepare.phase == "prepare" and prepare.player == P4
    judge = scheduler.next_phase()
    assert judge is not None and judge.phase == "judge" and judge.player == P4
    runtime.set_phase_context(judge.turn_id, judge.player, judge.phase)
    return runtime, TurnPhaseRules(runtime), recorder


def test_death_during_delayed_trick_discard_does_not_schedule_skip_or_publish_result() -> None:
    runtime, rules, recorder = _judge_phase_runtime()
    state = runtime.state
    indulgence = _deck_card(state, INDULGENCE)
    state.move_cards((indulgence,), ZoneRef(ZoneKind.JUDGE, P4))
    judgment = _top_matching(state, lambda card: card.suit == "spade")
    _set_top(state, judgment)
    runtime.triggers = KillTargetOnEvent(
        lambda event: (
            event.timing == "cards_moved"
            and event.payload.get("reason") == INDULGENCE_DISCARD_REASON
        ),
        P4,
    )

    outcome = drive(runtime, rules.resolve_judge_phase(P4))

    assert outcome.judged == (indulgence,)
    [resolution] = outcome.resolutions
    assert resolution.judgment == judgment
    assert resolution.skipped_phase is None and resolution.skipped_phase_id is None
    assert not resolution.skipped
    assert not state.players[P4].alive
    assert identity_victory(runtime) is None
    assert runtime.scheduler.skipped == []
    assert set(state.cards_in(ZoneRef(ZoneKind.DISCARD))) >= {indulgence, judgment}
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    timings = [event.timing for event in _events(recorder)]
    assert "delayed_trick.resolved" not in timings
    assert state.invariant_violations() == []


def test_automatic_loop_suppresses_phase_skipped_for_player_who_died_in_judge_phase() -> None:
    runtime, _rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    runtime.change_health(P4, -1, reason="test setup")
    indulgence = _deck_card(state, INDULGENCE)
    lightning = _deck_card(state, LIGHTNING)
    state.move_cards((lightning,), ZoneRef(ZoneKind.JUDGE, P4))
    state.move_cards((indulgence,), ZoneRef(ZoneKind.JUDGE, P4))
    first_judgment = _top_matching(
        state,
        lambda card: card.suit != "heart" and card.name not in (INDULGENCE, LIGHTNING),
    )
    second_judgment = _top_matching(
        state,
        lambda card: card.id != first_judgment and card.suit == "spade" and 2 <= card.rank <= 9,
    )
    _set_top(state, first_judgment, second_judgment)
    runtime.scheduler = TurnScheduler(
        TURN_PHASES,
        (P4, P5, P6, P7, P8, P1, P2, P3),
        lambda player: state.players[player].alive,
    )

    result = drive(runtime, run_game(runtime, max_phases=3))

    assert result.stop_reason == "max_phases"
    assert (result.phases_played, result.turns_started) == (3, 2)
    assert not state.players[P4].alive and state.players[P5].alive
    assert identity_victory(runtime) is None
    events = _events(recorder)
    skipped = [event for event in events if event.timing == PHASE_SKIPPED_EVENT]
    assert skipped == []
    starts = [
        (event.actor, event.payload["phase"]) for event in events if event.timing == "phase.start"
    ]
    assert starts == [(P4, "prepare"), (P4, "judge"), (P5, "prepare")]
    ends = [event.actor for event in events if event.timing == PHASE_END_EVENT]
    assert ends == [P4, P5]
    assert state.invariant_violations() == []
