"""Dying response windows after a rescue end at the current player's predecessor."""

from __future__ import annotations

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.standard_military.identity import identity_victory
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_identity_rules import (
    P1,
    P2,
    P4,
    _identity_runtime,
)

DYING_RESCUE = "standard_military.basic/dying_rescue"


class RescuePolicy:
    """P1 declines once then tries to rescue; P4 rescues once; others decline."""

    def __init__(self) -> None:
        self.p1_calls = 0
        self.p4_used = False

    def __call__(
        self, observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert request.context.reason == DYING_RESCUE
        assert view.kind == "optional" and view.children
        inner = view.children[0]
        if observation.observer == P1:
            self.p1_calls += 1
            if self.p1_calls == 1:
                return Selection("none")
            return Selection("some", items=(pick(inner.options[0].handle),))
        if observation.observer == P4 and not self.p4_used:
            self.p4_used = True
            return Selection("some", items=(pick(inner.options[0].handle),))
        return Selection("none")


def test_rescue_restarts_at_rescuer_and_stops_at_current_players_predecessor() -> None:
    policy = RescuePolicy()
    runtime, rules, _recorder, ids = _identity_runtime(
        {1: ("桃",), 4: ("桃",)},
        policies={P1: ScriptedPolicy(policy), P4: ScriptedPolicy(policy)},
    )
    state = runtime.state
    p1_peach, p4_peach = ids[1][0], ids[4][0]
    state.players[P2].health = -1
    enter_play(runtime, P1, 1)

    outcome = drive(runtime, rules.context.resolve_dying(P2, P4))

    assert outcome.died and not outcome.rescued
    assert outcome.health_after == 0 and outcome.entered_at_health == -1
    assert [(rescue.rescuer, rescue.card) for rescue in outcome.rescues] == [(P4, p4_peach)]
    assert policy.p1_calls == 1 and policy.p4_used
    assert state.players[P2].health == 0 and not state.players[P2].alive
    assert state.hand(P1) == (p1_peach,)
    assert state.hand(P4) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (p4_peach,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert identity_victory(runtime) is None
    assert state.invariant_violations() == []
