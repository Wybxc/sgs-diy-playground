"""Dying settlement does not open entry windows or rescue work after terminal closure."""

from __future__ import annotations

import pytest

from sgs.contracts.trace import EventRecord
from sgs.rules.domain import RuleContext, RuleViolation
from sgs.rules.identity import Victory, VictoryReason, WinningSide
from sgs.rules.standard_military.identity import identity_victory
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import drive, enter_play
from tests.test_rule_multi_target_death import KillTargetOnEvent
from tests.test_standard_military_identity_rules import (
    P1,
    P4,
    REBELS,
    _identity_runtime,
)


def _events(recorder: MemoryRecorder) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


def _victory() -> Victory:
    return Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )


def test_production_dying_entry_after_terminal_is_rejected_without_events() -> None:
    runtime, rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    runtime.change_health(P1, -4, reason="test setup")
    runtime.change_health(P4, -4, reason="test setup: dying target")
    enter_play(runtime, P1, 1)
    drive(runtime, rules.context.resolve_damage(P1, P1, 4))
    assert identity_victory(runtime) == _victory()
    records_before = [record for record in recorder.records if isinstance(record, EventRecord)]

    with pytest.raises(RuleViolation, match="settlement is closed"):
        drive(runtime, rules.context.resolve_dying(P4, P1))

    assert state.players[P4].alive
    assert [
        record for record in recorder.records if isinstance(record, EventRecord)
    ] == records_before
    assert state.invariant_violations() == []


def test_fixture_dying_stops_after_terminal_during_entry_event() -> None:
    runtime, _rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    runtime.change_health(P1, -4, reason="test setup")
    runtime.change_health(P4, -4, reason="test setup: dying target")
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "dying.enter" and event.targets == (P4,),
        P1,
    )
    enter_play(runtime, P1, 1)
    context = RuleContext(runtime)

    outcome = drive(runtime, context.resolve_dying(P4, P1))

    assert outcome == _victory()
    assert state.players[P4].alive
    assert identity_victory(runtime) == _victory()
    events = _events(recorder)
    assert "death" not in [event.timing for event in events]
    assert state.invariant_violations() == []
