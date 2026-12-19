"""A current player who dies during judgment does not re-move a departed card."""

from __future__ import annotations

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import EventRecord
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.standard_military.delayed import INDULGENCE
from sgs.rules.standard_military.identity import identity_victory
from sgs.rules.standard_military.loop import PHASE_END_EVENT, run_game
from sgs.rules.standard_military.phases import TurnPhaseRules
from sgs.rules.standard_military.tricks import NULLIFY
from tests.helpers import ScriptedPolicy, drive
from tests.test_rule_multi_target_death import KillTargetOnEvent
from tests.test_standard_military_identity_rules import (
    P1,
    P2,
    P3,
    P4,
    P5,
    P6,
    P7,
    P8,
    _identity_runtime,
)

NULLIFY_REASON = "standard_military.tricks/nullify"


def _accept_nullify(
    observation: Observation, request: DecisionRequest, view: ChoiceView
) -> Selection:
    del observation
    assert request.context.reason == NULLIFY_REASON
    assert view.kind == "optional" and view.children
    inner = view.children[0]
    return Selection("some", items=(pick(inner.options[0].handle),))


def test_death_during_judgment_event_skips_later_delayed_trick_resolution() -> None:
    runtime, _rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    indulgence = next(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card].name == INDULGENCE
    )
    state.move_cards((indulgence,), ZoneRef(ZoneKind.JUDGE, P4))
    judgment_card = state.cards_in(ZoneRef(ZoneKind.DECK))[0]
    runtime.set_phase_context(1, P4, "judge")
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "judgment" and event.targets == (P4,),
        P4,
    )

    outcome = drive(runtime, TurnPhaseRules(runtime).resolve_judge_phase(P4))

    assert outcome.judged == (indulgence,)
    [resolution] = outcome.resolutions
    assert resolution.judgment == judgment_card
    assert resolution.skipped_phase is None and resolution.skipped_phase_id is None
    assert resolution.damage is None and resolution.moved_to is None
    assert not state.players[P4].alive
    assert identity_victory(runtime) is None
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert set(state.cards_in(ZoneRef(ZoneKind.DISCARD))) == {indulgence, judgment_card}
    assert state.invariant_violations() == []
    timings = [record.timing for record in recorder.records if isinstance(record, EventRecord)]
    assert "delayed_trick.resolved" not in timings


def test_automatic_loop_does_not_dispatch_phase_end_for_player_who_dies_resolving_phase() -> None:
    runtime, _rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    indulgence = next(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card].name == INDULGENCE
    )
    state.move_cards((indulgence,), ZoneRef(ZoneKind.JUDGE, P4))
    runtime.scheduler = TurnScheduler(
        ("judge",),
        (P4, P5, P6, P7, P8, P1, P2, P3),
        lambda player: state.players[player].alive,
    )
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "judgment" and event.targets == (P4,),
        P4,
    )

    result = drive(runtime, run_game(runtime, max_phases=1))

    assert result.stop_reason == "max_phases"
    assert result.phases_played == 1 and result.turns_started == 1
    assert not state.players[P4].alive
    assert identity_victory(runtime) is None
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    assert [
        event for event in events if event.timing == PHASE_END_EVENT and event.actor == P4
    ] == []
    assert state.invariant_violations() == []


def test_automatic_loop_skips_dead_players_remaining_queued_phases_without_counting() -> None:
    runtime, _rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    indulgence = next(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card].name == INDULGENCE
    )
    state.move_cards((indulgence,), ZoneRef(ZoneKind.JUDGE, P4))
    runtime.scheduler = TurnScheduler(
        ("prepare", "judge", "draw", "play", "discard", "end"),
        (P4, P5, P6, P7, P8, P1, P2, P3),
        lambda player: state.players[player].alive,
    )
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "judgment" and event.targets == (P4,),
        P4,
    )

    result = drive(runtime, run_game(runtime, max_phases=4))

    assert result.stop_reason == "max_phases"
    assert result.phases_played == 4
    assert result.turns_started == 2
    assert not state.players[P4].alive
    assert state.players[P5].alive
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    starts = [event for event in events if event.timing == "phase.start"]
    assert [(event.actor, event.payload["phase"]) for event in starts] == [
        (P4, "prepare"),
        (P4, "judge"),
        (P5, "prepare"),
        (P5, "judge"),
    ]


def test_death_during_judge_nullification_stops_before_canceled_discard() -> None:
    runtime, _rules, recorder, ids = _identity_runtime(
        {5: (NULLIFY,)},
        policies={P5: ScriptedPolicy(_accept_nullify)},
    )
    state = runtime.state
    indulgence = next(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card].name == INDULGENCE
    )
    state.move_cards((indulgence,), ZoneRef(ZoneKind.JUDGE, P4))
    nullify = ids[5][0]
    runtime.set_phase_context(1, P4, "judge")
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "card_committed" and event.source_card == nullify,
        P4,
    )

    outcome = drive(runtime, TurnPhaseRules(runtime).resolve_judge_phase(P4))

    assert outcome.judged == (indulgence,)
    [resolution] = outcome.resolutions
    assert resolution.judgment is None
    assert len(resolution.nullifications) == 1 and resolution.nullifications[0].effective
    assert not state.players[P4].alive
    assert identity_victory(runtime) is None
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert set(state.cards_in(ZoneRef(ZoneKind.DISCARD))) == {indulgence, nullify}
    timings = [record.timing for record in recorder.records if isinstance(record, EventRecord)]
    assert "judgment" not in timings and "delayed_trick.resolved" not in timings
    assert state.invariant_violations() == []
