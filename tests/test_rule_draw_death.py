"""A draw event is not published for a player who dies during the card move."""

from __future__ import annotations

from sgs.contracts.trace import EventRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.standard_military.identity import identity_victory
from tests.helpers import drive, enter_play
from tests.test_rule_multi_target_death import KillTargetOnEvent
from tests.test_standard_military_identity_rules import P2, _identity_runtime

DRAW_REASON = "test draw before death"


def test_draw_does_not_publish_cards_drawn_after_user_death_in_move_event() -> None:
    runtime, rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    top_card = state.cards_in(ZoneRef(ZoneKind.DECK))[0]
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "cards_moved" and event.payload.get("reason") == DRAW_REASON,
        P2,
    )
    enter_play(runtime, P2, 1)

    drawn = drive(
        runtime,
        rules.context.draw_with_recycle(P2, 1, reason=DRAW_REASON),
    )

    assert drawn == (top_card,)
    assert not state.players[P2].alive
    assert state.hand(P2) == ()
    assert top_card in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert identity_victory(runtime) is None
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    assert not [event for event in events if event.timing == "cards_drawn" and event.actor == P2]
    assert state.invariant_violations() == []
