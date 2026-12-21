"""Production observation exposes only neutral completed public event headers."""

from __future__ import annotations

from collections import Counter

from sgs.contracts.cards import CardKind
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import PublicEvent, VisibleCard, VisibleMark
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain.marks import SKILL_MARK_NAMESPACE
from sgs.rules.identity import Role
from sgs.rules.standard_military import build_target_deck
from sgs.rules.standard_military.observation import build_production_observation
from sgs.rules.standard_military.play import CHAIN_KEY, CHAIN_NAMESPACE
from sgs.rules.standard_military.session_state import standard_military_state
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime
from tests.test_standard_military_identity_rules import (
    P1,
    P2,
    P3,
    P4,
    ROSTER,
    _identity_runtime,
    assign_identity_roles,
)

SEATS = tuple(range(1, 9))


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


def test_public_observation_projects_judge_logical_name_chain_and_public_skill_marks() -> None:
    runtime, _rules, _recorder, _ids = _identity_runtime({2: ("闪",)})
    state = runtime.state
    converted = state.hand(P2)[0]
    state.move_cards((converted,), ZoneRef(ZoneKind.JUDGE, P2))
    standard_military_state(runtime).delayed_trick_names[converted] = "乐不思蜀"
    runtime.set_mark(P2, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    runtime.set_mark(P2, SKILL_MARK_NAMESPACE, "storm", 2)
    runtime.set_mark(P2, SKILL_MARK_NAMESPACE, "expired", 0)
    runtime.set_mark(P2, "private.probe", "secret", 7)

    observation = build_production_observation(runtime, P1)
    views = {view.id: view for view in observation.players}

    physical = state.cards[converted]
    assert views[P2].judge == (
        VisibleCard(
            physical.id,
            physical.name,
            physical.suit,
            physical.rank,
            logical_name="乐不思蜀",
            kind=physical.kind,
        ),
    )
    assert views[P2].judge[0].name != views[P2].judge[0].logical_name
    assert views[P2].chained is True
    assert views[P3].chained is False
    assert views[P2].public_marks == (VisibleMark(SKILL_MARK_NAMESPACE, "storm", 2),)
    assert views[P3].public_marks == ()
    assert "private.probe" not in repr(observation)
    assert "secret" not in repr(observation)
    assert views[P2].hand is None


def test_public_observation_exposes_printed_card_kind_without_losing_hidden_hands() -> None:
    runtime, _rules, _recorder, _ids = _runtime(
        {1: ("八卦阵", "杀", "无中生有"), 2: ("桃",)},
        seats=(1, 2),
    )
    observation = build_production_observation(runtime, P1)
    views = {view.id: view for view in observation.players}

    assert [card.kind for card in views[P1].hand or ()] == [
        CardKind.EQUIPMENT,
        CardKind.BASIC,
        CardKind.TRICK,
    ]
    assert views[P2].hand is None
    assert Counter(card.kind for card in build_target_deck()) == {
        CardKind.BASIC: 85,
        CardKind.TRICK: 50,
        CardKind.EQUIPMENT: 26,
    }


def test_observation_is_unchanged_by_permuting_hidden_hands_deck_and_hidden_roles() -> None:
    first, _fr, _frec, first_ids = _runtime(
        {1: (), 2: ("杀", "闪"), 3: ("桃", "闪")},
        seats=SEATS,
    )
    second, _sr, _srec, _second_ids = _runtime(
        {1: (), 2: ("桃", "闪"), 3: ("杀", "闪")},
        seats=SEATS,
    )
    assert len(first.state.hand(P2)) == len(second.state.hand(P2)) == 2
    assert len(first.state.hand(P3)) == len(second.state.hand(P3)) == 2
    assert first_ids[2][0] != first_ids[3][0]
    assign_identity_roles(first.state, ROSTER)
    swapped_roles = {
        **ROSTER,
        P2: Role.REBEL,
        P4: Role.LOYALIST,
    }
    assign_identity_roles(second.state, swapped_roles)
    second_deck = second.state.cards_in(ZoneRef(ZoneKind.DECK))
    second.state.zones[ZoneRef(ZoneKind.DECK)][:] = reversed(second_deck)

    first_observation = build_production_observation(first, P1)
    second_observation = build_production_observation(second, P1)

    assert first_observation == second_observation
    assert first.state.hand(P2) != second.state.hand(P2)
    assert first.state.cards_in(ZoneRef(ZoneKind.DECK)) != second.state.cards_in(
        ZoneRef(ZoneKind.DECK)
    )
    assert all(
        view.revealed_role is None and view.own_role is None
        for view in first_observation.players
        if view.id != P1
    )
    assert next(view for view in first_observation.players if view.id == P1).own_role == "lord"
