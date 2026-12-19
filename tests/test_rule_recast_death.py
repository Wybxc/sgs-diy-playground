"""Recast stops its draw step if its user departs during the discard move."""

from __future__ import annotations

from sgs.contracts.trace import EventRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.standard_military.identity import identity_victory
from sgs.rules.standard_military.tricks import IRON_CHAIN, TrickCardRules
from tests.helpers import drive, enter_play
from tests.test_rule_multi_target_death import KillTargetOnEvent
from tests.test_standard_military_identity_rules import P4, _identity_runtime

RECAST_REASON = "standard_military.tricks/recast-Iron-Chain"


def test_recast_user_departing_during_discard_move_does_not_draw() -> None:
    runtime, _rules, recorder, ids = _identity_runtime({4: (IRON_CHAIN,)})
    state = runtime.state
    iron_chain = ids[4][0]
    runtime.triggers = KillTargetOnEvent(
        lambda event: (
            event.timing == "cards_moved" and event.payload.get("reason") == RECAST_REASON
        ),
        P4,
    )
    enter_play(runtime, P4, 1)

    outcome = drive(runtime, TrickCardRules(runtime).recast_iron_chain(P4, iron_chain))

    assert outcome.drawn == ()
    assert not state.players[P4].alive
    assert state.hand(P4) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD))[-1:] == (iron_chain,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert identity_victory(runtime) is None
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    assert not [event for event in events if event.timing == "cards_drawn" and event.actor == P4]
    assert state.invariant_violations() == []
