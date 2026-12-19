"""Domain actions cannot execute after terminal settlement closure."""

from __future__ import annotations

import pytest

from sgs.contracts.ids import PlayerId
from sgs.rules.domain import RuleViolation
from sgs.rules.identity import Victory, VictoryReason, WinningSide
from sgs.rules.standard_military.identity import identity_victory
from tests.helpers import drive, enter_play
from tests.test_standard_military_identity_rules import REBELS, _identity_runtime

P1, P2, P4 = PlayerId(1), PlayerId(2), PlayerId(4)


def test_bound_domain_action_is_unavailable_and_rejected_after_terminal_victory() -> None:
    runtime, rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    runtime.change_health(P1, -4, reason="test setup")
    enter_play(runtime, P4, 1)
    drive(runtime, rules.context.resolve_damage(P4, P1, 4))
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    before = state.snapshot()
    record_count = len(recorder.records)

    draw = rules.context.draw_with_recycle(P2, 1, reason="test post-terminal draw")

    assert not draw.available()
    with pytest.raises(RuleViolation, match="settlement is closed"):
        drive(runtime, draw)
    assert state.snapshot() == before
    assert len(recorder.records) == record_count
