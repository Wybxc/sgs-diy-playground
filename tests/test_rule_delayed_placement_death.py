"""Delayed-trick placement revalidates its destination after the movement event."""

from __future__ import annotations

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.standard_military.delayed import (
    INDULGENCE,
    LIGHTNING,
    DelayedTrickUseStatus,
)
from sgs.rules.standard_military.identity import identity_victory
from sgs.rules.standard_military.tricks import TrickCardRules
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_rule_multi_target_death import KillTargetOnEvent
from tests.test_standard_military_identity_rules import (
    P1,
    P2,
    P4,
    _identity_runtime,
)

PLACE_REASON = "standard_military.delayed/Indulgence placed in judge zone"
CANCEL_MOVE_REASON = "standard_military.delayed/Lightning canceled; moved to next legal judge zone"
NULLIFY_REASON = "standard_military.tricks/nullify"


def _nullify_once_then_decline(
    observation: Observation, request: DecisionRequest, view: ChoiceView
) -> Selection:
    if request.context.reason != NULLIFY_REASON:
        raise AssertionError(f"unexpected decision {request.context.reason}")
    assert view.kind == "optional"
    if observation.observer == P2 and view.children:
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


def test_destination_killed_during_canceled_lightning_transfer_reports_discard() -> None:
    runtime, _rules, _recorder, ids = _identity_runtime(
        {1: (LIGHTNING,), 2: ("无懈可击",)},
        policies={P2: ScriptedPolicy(_nullify_once_then_decline)},
    )
    state = runtime.state
    lightning = ids[1][0]
    runtime.triggers = KillTargetOnEvent(
        lambda event: (
            event.timing == "cards_moved" and event.payload.get("reason") == CANCEL_MOVE_REASON
        ),
        P2,
    )
    enter_play(runtime, P1, 1)

    outcome = drive(runtime, TrickCardRules(runtime).use_lightning(P1, lightning))

    assert outcome.status is DelayedTrickUseStatus.NULLIFIED
    assert outcome.destination is None
    assert not state.players[P2].alive
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P2)) == ()
    assert lightning in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert identity_victory(runtime) is None
    assert state.invariant_violations() == []
