"""Delayed-trick placement revalidates its destination after the movement event."""

from __future__ import annotations

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import EventRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.standard_military.delayed import (
    INDULGENCE,
    LIGHTNING,
    DelayedTrickUseStatus,
)
from sgs.rules.standard_military.identity import identity_victory
from sgs.rules.standard_military.phases import TurnPhaseRules
from sgs.rules.standard_military.tricks import TrickCardRules
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_rule_multi_target_death import KillTargetOnEvent
from tests.test_standard_military_identity_rules import (
    P1,
    P2,
    P4,
    P5,
    _identity_runtime,
)

PLACE_REASON = "standard_military.delayed/Indulgence placed in judge zone"
NULLIFY_REASON = "standard_military.tricks/nullify"
JUDGE_FAILED_MOVE_REASON = "standard_military.delayed/Lightning moved to next legal judge zone"
JUDGE_CANCEL_MOVE_REASON = (
    "standard_military.delayed/Lightning nullified before judgment; "
    + "moved to next legal judge zone"
)


def _nullify_once_then_decline(
    observation: Observation, request: DecisionRequest, view: ChoiceView
) -> Selection:
    del observation
    if request.context.reason != NULLIFY_REASON:
        raise AssertionError(f"unexpected decision {request.context.reason}")
    assert view.kind == "optional"
    if view.children:
        options = view.children[0].options
        if options:
            return Selection("some", items=(pick(options[0].handle),))
    return Selection("none")


def test_target_killed_during_indulgence_placement_reports_unavailable() -> None:
    runtime, _rules, _recorder, ids = _identity_runtime({1: (INDULGENCE,)})
    state = runtime.state
    indulgence = ids[1][0]
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "cards_moved" and event.payload.get("reason") == PLACE_REASON,
        P4,
    )
    enter_play(runtime, P1, 1)

    outcome = drive(runtime, TrickCardRules(runtime).use_indulgence(P1, indulgence, P4))

    assert outcome.status is DelayedTrickUseStatus.UNAVAILABLE
    assert outcome.destination is None and not outcome.placed
    assert not state.players[P4].alive
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P4)) == ()
    assert indulgence in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert identity_victory(runtime) is None
    assert state.invariant_violations() == []


def test_play_phase_lightning_places_without_response_or_relocation() -> None:
    runtime, _rules, _recorder, ids = _identity_runtime(
        {1: (LIGHTNING,), 2: ("无懈可击",)},
        policies={P2: ScriptedPolicy(_nullify_once_then_decline)},
    )
    state = runtime.state
    lightning = ids[1][0]
    second_lightning = next(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card].name == LIGHTNING
    )
    state.move_cards((second_lightning,), ZoneRef(ZoneKind.JUDGE, P2))
    enter_play(runtime, P1, 1)

    outcome = drive(runtime, TrickCardRules(runtime).use_lightning(P1, lightning))

    assert outcome.status is DelayedTrickUseStatus.PLACED
    assert outcome.destination == P1
    assert outcome.effects == outcome.nullifications == ()
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P1)) == (lightning,)
    assert state.hand(P2) == (ids[2][0],)
    assert state.players[P2].alive
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P2)) == (second_lightning,)
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P4)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert identity_victory(runtime) is None
    assert state.invariant_violations() == []


def test_judge_failure_lightning_transfer_destination_death_reports_discard() -> None:
    runtime, _rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    lightning = next(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card].name == LIGHTNING
    )
    state.move_cards((lightning,), ZoneRef(ZoneKind.JUDGE, P4))
    judgment = next(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card].suit == "spade" and not 2 <= state.cards[card].rank <= 9
    )
    state.move_cards((judgment,), ZoneRef(ZoneKind.DISCARD))
    state.move_cards((judgment,), ZoneRef(ZoneKind.DECK), placement="top")
    runtime.triggers = KillTargetOnEvent(
        lambda event: (
            event.timing == "cards_moved"
            and event.payload.get("reason") == JUDGE_FAILED_MOVE_REASON
        ),
        P5,
    )
    runtime.set_phase_context(1, P4, "judge")

    outcome = drive(runtime, TurnPhaseRules(runtime).resolve_judge_phase(P4))

    [resolution] = outcome.resolutions
    assert resolution.judgment == judgment
    assert resolution.moved_to is None
    assert not state.players[P5].alive
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P5)) == ()
    assert lightning in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    resolved = [
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == "delayed_trick.resolved"
    ]
    assert resolved and resolved[-1].payload["moved_to"] is None
    assert state.invariant_violations() == []


def test_canceled_judge_lightning_transfer_destination_death_reports_discard() -> None:
    runtime, _rules, _recorder, ids = _identity_runtime(
        {5: ("无懈可击",)},
        policies={P5: ScriptedPolicy(_nullify_once_then_decline)},
    )
    state = runtime.state
    nullify = ids[5][0]
    lightning = next(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card].name == LIGHTNING
    )
    state.move_cards((lightning,), ZoneRef(ZoneKind.JUDGE, P4))
    runtime.triggers = KillTargetOnEvent(
        lambda event: (
            event.timing == "cards_moved"
            and event.payload.get("reason") == JUDGE_CANCEL_MOVE_REASON
        ),
        P5,
    )
    runtime.set_phase_context(1, P4, "judge")

    outcome = drive(runtime, TurnPhaseRules(runtime).resolve_judge_phase(P4))

    [resolution] = outcome.resolutions
    assert resolution.judgment is None
    assert len(resolution.nullifications) == 1
    assert resolution.nullifications[0].user == P5
    assert resolution.moved_to is None
    assert not state.players[P5].alive
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P5)) == ()
    assert lightning in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert nullify in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []
