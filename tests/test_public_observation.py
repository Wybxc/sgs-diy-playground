"""Production observation exposes only neutral completed public event headers."""

from __future__ import annotations

from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import PublicEvent
from sgs.rules.standard_military.observation import build_production_observation
from tests.helpers import drive, enter_play
from tests.test_standard_military_identity_rules import P1, P2, _identity_runtime


def test_production_observation_projects_only_neutral_whitelisted_completed_events() -> None:
    runtime, _rules, _recorder, _ids = _identity_runtime({})
    enter_play(runtime, P1, 1)
    assert build_production_observation(runtime, P2).public_events == ()

    public_event = drive(
        runtime,
        runtime.dispatch(
            "phase.start",
            actor=P1,
            targets=(P1,),
            summary="private role_assignment must not be copied into policy observations",
            payload={
                "role_assignment": [
                    {"player": 2, "role": "rebel"},
                    {"player": 3, "role": "loyalist"},
                ],
                "hidden_hand": [91, 92],
            },
        ),
    )
    drive(
        runtime,
        runtime.dispatch(
            "internal.private_probe",
            actor=P2,
            targets=(P1,),
            summary="must stay outside the public projection",
            payload={"hidden_role": "renegade"},
        ),
    )

    observer_a = build_production_observation(runtime, P1)
    observer_b = build_production_observation(runtime, P2)
    assert public_event.id > 0
    assert observer_a.public_events == observer_b.public_events
    assert all(event.summary == "" for event in observer_a.public_events)
    assert all(event.kind != "internal.private_probe" for event in observer_a.public_events)
    assert observer_a.public_events == (
        PublicEvent(
            sequence=public_event.id,
            kind="phase.start",
            actor=P1,
            targets=(P1,),
            summary="",
        ),
    )


def test_incomplete_or_failed_events_do_not_enter_completed_public_history() -> None:
    runtime, _rules, _recorder, _ids = _identity_runtime({})

    async def fail_inside(_event: object) -> None:
        current = build_production_observation(runtime, P2)
        assert all(event.kind != "phase.end" for event in current.public_events)
        raise RuntimeError("failed probe")

    try:
        drive(
            runtime,
            runtime.dispatch(
                "phase.end",
                actor=P1,
                targets=(P1,),
                summary="this event will fail",
                during=fail_inside,
            ),
        )
    except RuntimeError as error:
        assert str(error) == "failed probe"
    else:  # pragma: no cover
        raise AssertionError("dispatch should propagate the failure")

    after = build_production_observation(runtime, P2)
    assert all(event.kind != "phase.end" for event in after.public_events)


def test_public_event_projection_does_not_expose_hidden_state_or_rule_payloads() -> None:
    runtime, _rules, _recorder, _ids = _identity_runtime({})
    before_a = build_production_observation(runtime, P1)
    before_b = build_production_observation(runtime, P2)
    drive(
        runtime,
        runtime.dispatch(
            "damage.after",
            actor=P2,
            targets=(P1,),
            summary="hidden details",
            payload={"private_card": 99, "hidden_role": "rebel", "amount": 3},
        ),
    )
    after_a = build_production_observation(runtime, P1)
    after_b = build_production_observation(runtime, P2)
    assert before_a.public_events == before_b.public_events
    assert after_a.public_events == after_b.public_events
    newest = after_a.public_events[-1]
    assert newest.kind == "damage.after"
    assert newest.actor == PlayerId(2) and newest.targets == (PlayerId(1),)
    assert newest.summary == ""
    assert "99" not in newest.summary and "rebel" not in newest.summary
