"""damage.after observes final health after a dying rescue, not intermediate zero."""

from __future__ import annotations

from sgs.contracts.trace import EventRecord
from sgs.engine.events import GameEvent
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain.damage import Damage, typed_window
from sgs.rules.standard_military.basic import PEACH, SLASH
from tests.helpers import drive, enter_play
from tests.test_standard_military_identity_rules import P3, P4, _identity_runtime


def test_damage_after_event_reports_health_after_successful_rescue() -> None:
    runtime, rules, recorder, ids = _identity_runtime({4: (SLASH,), 3: (PEACH,)})
    state = runtime.state
    slash = ids[4][0]
    peach = ids[3][0]
    runtime.change_health(P3, -3, reason="test setup: target at one health")
    enter_play(runtime, P4, 1)

    outcome = drive(runtime, rules.use_slash(P4, slash, P3))

    assert outcome.damage is not None
    assert outcome.damage.hp_after_application == 0
    assert outcome.damage.hp_after_resolution == 1
    assert state.players[P3].alive and state.players[P3].health == 1
    assert state.hand(P3) == ()
    assert peach in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    after = next(event for event in events if event.timing == "damage.after")
    assert after.payload["alive"] is True
    assert after.payload["health_after"] == 1
    view = typed_window(
        GameEvent(
            id=after.id,
            timing=after.timing,
            parent=after.parent,
            actor=after.actor,
            targets=after.targets,
            source_card=after.source_card,
            source_skill=after.source_skill,
            summary=after.summary,
            payload=after.payload,
        )
    )
    assert isinstance(view, Damage) and view.health_after == 1 and view.target_alive
    assert state.invariant_violations() == []
