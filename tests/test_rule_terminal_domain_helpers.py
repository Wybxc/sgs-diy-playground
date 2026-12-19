"""Direct deck and reveal domain helpers reject calls after terminal closure."""

from __future__ import annotations

import pytest

from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import RuleViolation
from sgs.rules.domain.deck import draw_with_recycle, ensure_draw_pile
from sgs.rules.identity import Victory, VictoryReason, WinningSide
from sgs.rules.standard_military.identity import identity_victory
from tests.helpers import drive, enter_play
from tests.test_standard_military_identity_rules import (
    P1,
    P2,
    REBELS,
    _identity_runtime,
)


def _terminal_runtime():
    runtime, rules, recorder, ids = _identity_runtime({2: ("杀",)})
    state = runtime.state
    held = ids[2][0]
    runtime.change_health(P1, -4, reason="test setup")
    enter_play(runtime, P1, 1)
    drive(runtime, rules.context.resolve_damage(P1, P1, 4))
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert state.hand(P2) == (held,)
    return runtime, rules, recorder, held


@pytest.mark.parametrize("helper", ["draw", "ensure", "reveal"])
def test_direct_domain_helper_rejects_post_terminal_call_without_mutation(helper: str) -> None:
    runtime, rules, recorder, held = _terminal_runtime()
    state = runtime.state
    before = state.snapshot()
    records_before = len(recorder.records)
    if helper == "draw":
        program = draw_with_recycle(
            rules.context,
            P2,
            1,
            reason="test post-terminal draw",
        )
    elif helper == "ensure":
        program = ensure_draw_pile(
            rules.context,
            1,
            reason="test post-terminal ensure",
        )
    else:
        program = rules.context.reveal_hand_card(
            P2,
            held,
            reason="test post-terminal reveal",
        )

    with pytest.raises(RuleViolation, match="closed"):
        drive(runtime, program)

    assert state.snapshot() == before
    assert len(recorder.records) == records_before
    assert held in state.hand(P2)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
