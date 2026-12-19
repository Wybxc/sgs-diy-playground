"""Automatic public-history identity evidence, model ablation, and privacy."""

from __future__ import annotations

import pytest

from sgs.contracts.action import ActionView
from sgs.contracts.choice import ChoiceView, OptionView, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import (
    DecisionContext,
    DecisionRequest,
    Observation,
    PlayerView,
    PublicEvent,
)
from sgs.strategy.behavior import (
    DEFAULT_PUBLIC_BEHAVIOR_MODELS,
    PUBLIC_LORD_HOSTILITY_MODEL,
    PUBLIC_LORD_SUPPORT_MODEL,
    PublicBehaviorModel,
)
from sgs.strategy.policies import BeliefStructuredPolicy
from sgs.strategy.sdk.policy import run_policy
from tests.helpers import drive, enter_play
from tests.test_standard_military_identity_rules import P1, P2, P3, _identity_runtime

SEATS = tuple(PlayerId(seat) for seat in range(1, 9))


def _slash(target: PlayerId) -> ActionView:
    return ActionView(
        "use_card",
        (
            ("user", int(P1)),
            ("name", "杀"),
            ("operation", "use"),
            ("materials", []),
            ("targets", [int(target)]),
            ("selections", []),
            ("source_skill", None),
            ("source_instance", None),
            ("waivers", []),
        ),
    )


CHOICE = ChoiceView(
    "options",
    "选择目标",
    options=(
        OptionView("p3", "后排列的较低威胁目标", action=_slash(P3)),
        OptionView("p2", "高威胁目标", action=_slash(P2)),
    ),
)


def _request(decision_id: int = 1) -> DecisionRequest:
    return DecisionRequest(
        DecisionContext(
            decision_id=decision_id,
            player=P1,
            reason="test.public_behavior",
            turn=1,
            phase="play",
        ),
        "options",
    )


def _observation(
    *,
    events: tuple[PublicEvent, ...] = (),
    revealed_lord: bool = True,
    observer: PlayerId = P1,
) -> Observation:
    players = tuple(
        PlayerView(
            player,
            f"seat-{int(player)}",
            4,
            4,
            True,
            0,
            (),
            revealed_role=("lord" if revealed_lord and player == P1 else None),
            own_role="lord" if player == observer else None,
        )
        for player in SEATS
    )
    return Observation(
        observer=observer,
        turn=1,
        phase="play",
        active_player=observer,
        alive=SEATS,
        players=players,
        public_events=events,
    )


def test_public_behavior_events_update_joint_belief_once_and_keep_public_provenance() -> None:
    events = (
        PublicEvent(10, "damage.after", P2, (P1,), ""),
        PublicEvent(11, "healed", P3, (P1,), ""),
        PublicEvent(12, "damage.after", P2, (P3,), ""),
        PublicEvent(13, "card_committed", P2, (P2,), ""),
    )
    observation = _observation(events=events)
    policy = BeliefStructuredPolicy()
    selected = run_policy(policy, observation, _request(), CHOICE)

    assert selected == pick("p2")
    belief = policy.current_belief
    assert belief is not None
    assert belief.probability(P2, "rebel") > 4 / 7
    assert belief.probability(P3, "loyalist") > 2 / 7
    assert len(belief.evidence) == 2
    assert [item.evidence.public_event_sequence for item in belief.evidence] == [10, 11]
    assert {item.evidence.source for item in belief.evidence} == {
        PUBLIC_LORD_HOSTILITY_MODEL.source,
        PUBLIC_LORD_SUPPORT_MODEL.source,
    }
    assert policy.telemetry.decisions[-1].covered
    assert f"identity-evidence:{PUBLIC_LORD_HOSTILITY_MODEL.source}" in (
        policy.telemetry.decisions[-1].sources
    )

    run_policy(policy, observation, _request(decision_id=2), CHOICE)
    repeated = policy.current_belief
    assert repeated is not None
    assert len(repeated.evidence) == 2
    assert repeated.weights == belief.weights


def test_behavior_requires_public_lord_target_and_ignores_self_or_private_events() -> None:
    events = (
        PublicEvent(1, "damage.after", P2, (P1,), ""),
        PublicEvent(2, "healed", P1, (P1,), ""),
        PublicEvent(3, "damage.after", P1, (P2,), ""),
    )
    hidden_lord = _observation(events=events, revealed_lord=False)
    hidden_policy = BeliefStructuredPolicy()
    run_policy(hidden_policy, hidden_lord, _request(), CHOICE)
    hidden_belief = hidden_policy.current_belief
    assert hidden_belief is not None
    assert hidden_belief.evidence == ()
    assert hidden_belief.probability(P2, "rebel") == pytest.approx(4 / 7)

    visible_policy = BeliefStructuredPolicy()
    run_policy(visible_policy, _observation(events=events), _request(), CHOICE)
    visible_belief = visible_policy.current_belief
    assert visible_belief is not None
    assert len(visible_belief.evidence) == 1
    assert visible_belief.evidence[0].evidence.actor == P2


def test_behavior_models_are_replaceable_versioned_and_can_be_ablated() -> None:
    event = (PublicEvent(7, "damage.after", P2, (P1,), ""),)
    observation = _observation(events=event)
    ablated = BeliefStructuredPolicy(behavior_models=())
    default = BeliefStructuredPolicy()
    custom_model = PublicBehaviorModel(
        model_id="test.custom-lord-signal",
        version="3",
        event_kinds=frozenset({"damage.after"}),
        role_rates={"lord": 0.2, "loyalist": 0.3, "rebel": 0.4, "renegade": 0.35},
        peer_baseline=0.31,
    )
    custom = BeliefStructuredPolicy(behavior_models=(custom_model,))

    for policy in (ablated, default, custom):
        run_policy(policy, observation, _request(), CHOICE)

    ablated_belief = ablated.current_belief
    default_belief = default.current_belief
    custom_belief = custom.current_belief
    assert ablated_belief is not None and default_belief is not None and custom_belief is not None
    assert ablated_belief.evidence == ()
    assert ablated_belief.probability(P2, "rebel") == pytest.approx(4 / 7)
    assert len(default_belief.evidence) == 1
    assert len(custom_belief.evidence) == 1
    assert custom_belief.evidence[0].evidence.source.startswith("test.custom-lord-signal@3#")
    changed_model = PublicBehaviorModel(
        model_id="test.custom-lord-signal",
        version="3",
        event_kinds=frozenset({"damage.after"}),
        role_rates={"lord": 0.2, "loyalist": 0.35, "rebel": 0.4, "renegade": 0.35},
        peer_baseline=0.31,
    )
    changed = BeliefStructuredPolicy(behavior_models=(changed_model,))
    assert changed_model.source != custom_model.source
    assert changed.version != custom.version
    assert len({ablated.version, default.version, custom.version}) == 3
    assert default.behavior_models == DEFAULT_PUBLIC_BEHAVIOR_MODELS
    assert custom.behavior_models == (custom_model,)
    manifest = custom_model.manifest()
    assert manifest["model_id"] == "test.custom-lord-signal"
    assert manifest["version"] == "3"
    assert manifest["target"] == "public_lord"

    with pytest.raises(ValueError, match="duplicate model sources"):
        BeliefStructuredPolicy(behavior_models=(custom_model, custom_model))
    with pytest.raises(ValueError, match="peer baseline is zero"):
        PublicBehaviorModel(
            model_id="test.bad",
            version="1",
            event_kinds=frozenset({"damage.after"}),
            role_rates={"rebel": 0.2},
            peer_baseline=0.0,
            smoothing=0.0,
        )


def test_hidden_role_and_hand_states_do_not_change_behavior_policy_output_or_telemetry() -> None:
    event = (PublicEvent(9, "damage.after", P2, (P1,), ""),)
    first_observation = _observation(events=event)
    second_observation = _observation(events=event)
    first = BeliefStructuredPolicy()
    second = BeliefStructuredPolicy()
    assert run_policy(first, first_observation, _request(), CHOICE) == run_policy(
        second, second_observation, _request(), CHOICE
    )
    assert first.telemetry.to_dict() == second.telemetry.to_dict()
    first_belief = first.current_belief
    second_belief = second.current_belief
    assert first_belief is not None and second_belief is not None
    assert first_belief.marginals() == second_belief.marginals()


def test_real_production_observation_drives_automatic_identity_behavior_evidence() -> None:
    runtime, rules, _recorder, _ids = _identity_runtime({})
    enter_play(runtime, P1, 1)
    drive(runtime, rules.context.resolve_damage(P2, P1, 1))

    from sgs.rules.standard_military.observation import build_production_observation

    observation = build_production_observation(runtime, P1)
    behavior_events = [event for event in observation.public_events if event.kind == "damage.after"]
    assert len(behavior_events) == 1
    assert behavior_events[0].actor == P2 and behavior_events[0].targets == (P1,)
    assert behavior_events[0].summary == ""

    policy = BeliefStructuredPolicy()
    run_policy(policy, observation, _request(), CHOICE)
    assert policy.current_belief is not None
    assert len(policy.current_belief.evidence) == 1
    applied = policy.current_belief.evidence[0].evidence
    assert applied.source == PUBLIC_LORD_HOSTILITY_MODEL.source
    assert applied.public_event_sequence == behavior_events[0].sequence
    assert policy.current_belief.probability(P2, "rebel") > 4 / 7
    assert policy.current_belief.probability(P1, "lord") == pytest.approx(1.0)
