"""Exact joint identity worlds, public behavior updates, relations, and policy use."""

from __future__ import annotations

import math

import pytest

from sgs.contracts.action import ActionView
from sgs.contracts.choice import ChoiceView, OptionView, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import (
    DecisionContext,
    DecisionRequest,
    Observation,
    PlayerView,
)
from sgs.strategy.identity import (
    IdentityBelief,
    IdentityEvidence,
)
from sgs.strategy.policies import BeliefStructuredPolicy
from sgs.strategy.relations import (
    assess_relationships,
    standard_identity_relation,
)
from sgs.strategy.sdk.policy import run_policy

SEATS = tuple(PlayerId(seat) for seat in range(1, 9))
FIRST_PLAYER = PlayerId(1)


def _observation(
    *,
    own_role: str | None = "lord",
    revealed: dict[PlayerId, str] | None = None,
    observer: PlayerId | None = None,
) -> Observation:
    observer = FIRST_PLAYER if observer is None else observer
    revealed = {} if revealed is None else revealed
    players = tuple(
        PlayerView(
            player,
            f"seat-{int(player)}",
            4,
            4,
            True,
            0,
            (),
            revealed_role=revealed.get(player),
            own_role=own_role if player == observer else None,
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
    )


def _request(player: PlayerId | None = None) -> DecisionRequest:
    player = FIRST_PLAYER if player is None else player
    return DecisionRequest(
        DecisionContext(
            decision_id=1,
            player=player,
            reason="test.identity_decision",
            turn=1,
            phase="play",
        ),
        "options",
    )


def _slash(observer: PlayerId, target: PlayerId) -> ActionView:
    return ActionView(
        "use_card",
        (
            ("user", int(observer)),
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


def test_identity_belief_enumerates_exact_legal_worlds_and_joint_probabilities() -> None:
    observation = _observation(
        own_role="lord",
        revealed={PlayerId(4): "rebel"},
    )
    belief = IdentityBelief.from_observation(observation)

    assert belief is not None
    assert belief.world_count == 60
    assert belief.probability(PlayerId(1), "lord") == 1.0
    assert belief.probability(PlayerId(4), "rebel") == 1.0
    assert belief.probability(PlayerId(1), "rebel") == 0.0
    assert belief.marginal(PlayerId(2)) == pytest.approx(
        {
            "lord": 0.0,
            "loyalist": 2 / 6,
            "rebel": 3 / 6,
            "renegade": 1 / 6,
        }
    )
    assert belief.joint_probability(
        {PlayerId(2): "loyalist", PlayerId(3): "loyalist"}
    ) == pytest.approx(1 / 15)
    assert belief.joint_probability(
        {PlayerId(2): "rebel", PlayerId(3): "loyalist"}
    ) == pytest.approx(1 / 5)
    assert belief.joint_probability({}) == 1.0
    assert belief.entropy() == pytest.approx(math.log(60))
    assert belief.summary()["world_count"] == 60
    assert sum(belief.marginals()[PlayerId(2)].values()) == pytest.approx(1.0)
    assert IdentityBelief.from_observation(_observation(own_role=None)) is None
    # A non-identity fixture with fewer seats has no applicable standard world set.
    assert (
        IdentityBelief.from_observation(
            Observation(
                observer=PlayerId(1),
                turn=1,
                phase="",
                active_player=PlayerId(1),
                alive=(PlayerId(1), PlayerId(2)),
                players=(
                    PlayerView(PlayerId(1), "one", 4, 4, True, 0, (), own_role="lord"),
                    PlayerView(PlayerId(2), "two", 4, 4, True, 0, ()),
                ),
            )
        )
        is None
    )


def test_calibrated_behavior_evidence_updates_joint_worlds_without_changing_conditionals() -> None:
    belief = IdentityBelief.from_observation(_observation(own_role="lord"))
    assert belief is not None
    before_rebel_p2 = belief.probability(PlayerId(2), "rebel")
    before_loyal_p2 = belief.probability(PlayerId(2), "loyalist")
    before_rebel_p3 = belief.probability(PlayerId(3), "rebel")
    before_conditional = (
        belief.joint_probability({PlayerId(2): "rebel", PlayerId(3): "loyalist"}) / before_rebel_p2
    )
    evidence = IdentityEvidence.calibrated(
        evidence_id="attack-lord-1",
        source="test.behavior-baseline@1",
        actor=PlayerId(2),
        role_rates={
            "lord": 0.5,
            "loyalist": 0.1,
            "rebel": 0.85,
            "renegade": 0.75,
        },
        peer_baseline=0.3,
        smoothing=0.001,
        public_decision_id=17,
        public_event_sequence=42,
    )

    updated = belief.update(evidence)

    assert updated.probability(PlayerId(2), "rebel") > before_rebel_p2
    assert updated.probability(PlayerId(2), "loyalist") < before_loyal_p2
    assert updated.probability(PlayerId(2), "renegade") > belief.probability(
        PlayerId(2), "renegade"
    )
    assert updated.probability(PlayerId(1), "lord") == pytest.approx(1.0)
    assert sum(updated.marginal(PlayerId(2)).values()) == pytest.approx(1.0)
    assert updated.probability(PlayerId(3), "rebel") < before_rebel_p3
    after_conditional = updated.joint_probability(
        {PlayerId(2): "rebel", PlayerId(3): "loyalist"}
    ) / updated.probability(PlayerId(2), "rebel")
    assert after_conditional == pytest.approx(before_conditional)
    assert updated.entropy() < belief.entropy()
    assert len(updated.evidence) == 1
    applied = updated.evidence[0]
    assert math.isfinite(applied.predictive_likelihood_ratio)
    assert applied.predictive_likelihood_ratio > 1.0
    assert applied.to_dict()["public_decision_id"] == 17
    assert applied.to_dict()["public_event_sequence"] == 42
    assert "role_likelihoods" in evidence.to_dict()

    zero_cell = IdentityEvidence.calibrated(
        evidence_id="zero-cell",
        source="test.calibration@1",
        actor=PlayerId(2),
        role_rates={
            "lord": 0.0,
            "loyalist": 0.0,
            "rebel": 0.0,
            "renegade": 0.0,
        },
        peer_baseline=0.0,
        smoothing=0.001,
    )
    assert all(value > 0 for _, value in zero_cell.role_likelihoods)
    with pytest.raises(ValueError, match="zero without smoothing"):
        IdentityEvidence.calibrated(
            evidence_id="bad",
            source="test",
            actor=PlayerId(2),
            role_rates={"rebel": 0.2},
            peer_baseline=0.0,
            smoothing=0.0,
        )
    incomplete = IdentityEvidence(
        "incomplete",
        "test",
        PlayerId(2),
        (("rebel", 2.0),),
    )
    with pytest.raises(ValueError, match="likelihood for role"):
        belief.update(incomplete)


def test_relation_assessments_and_belief_policy_update_target_priority_with_public_evidence() -> (
    None
):
    assert standard_identity_relation("lord", "loyalist") == "aligned"
    assert standard_identity_relation("lord", "rebel") == "opposed"
    assert standard_identity_relation("lord", "renegade") == "other"
    assert standard_identity_relation("rebel", "renegade") == "other"
    assert standard_identity_relation("renegade", "loyalist") == "opposed"

    observation = _observation(own_role="lord")
    belief = IdentityBelief.from_observation(observation)
    assert belief is not None
    relations = assess_relationships(belief)
    p2 = relations[PlayerId(2)]
    assert p2.aligned_probability == pytest.approx(2 / 7)
    assert p2.opposed_probability == pytest.approx(4 / 7)
    assert p2.other_probability == pytest.approx(1 / 7)
    assert p2.hostility_score == pytest.approx(2 / 7)
    assert p2.most_likely_role == "rebel"

    choice = ChoiceView(
        "options",
        "选择目标",
        options=(
            OptionView(
                "p3",
                "先出现的普通目标",
                action=_slash(PlayerId(1), PlayerId(3)),
            ),
            OptionView(
                "p2",
                "后出现的普通目标",
                action=_slash(PlayerId(1), PlayerId(2)),
            ),
        ),
    )
    base_policy = BeliefStructuredPolicy()
    assert run_policy(base_policy, observation, _request(), choice) == pick("p3")

    evidenced_policy = BeliefStructuredPolicy()
    evidence = IdentityEvidence.calibrated(
        evidence_id="attack-lord-2",
        source="test.behavior@1",
        actor=PlayerId(2),
        role_rates={
            "lord": 0.5,
            "loyalist": 0.1,
            "rebel": 0.9,
            "renegade": 0.5,
        },
        peer_baseline=0.3,
        public_decision_id=3,
    )
    evidenced_policy.observe_identity_evidence(evidence)
    selected = run_policy(evidenced_policy, observation, _request(), choice)

    assert selected == pick("p2")
    assert evidenced_policy.current_belief is not None
    assert evidenced_policy.current_belief.probability(PlayerId(2), "rebel") > 4 / 7
    assert (
        evidenced_policy.current_relationships[PlayerId(2)].hostility_score
        > evidenced_policy.current_relationships[PlayerId(3)].hostility_score
    )
    rationale = evidenced_policy.telemetry.decisions[-1]
    assert "identity-belief@1" in rationale.sources
    assert "identity-relations@1" in rationale.sources
    assert "identity-evidence:test.behavior@1" in rationale.sources
    # Non-identity fixtures automatically fall back legally with no hidden guess.
    fallback = BeliefStructuredPolicy()
    assert run_policy(fallback, _observation(own_role=None), _request(), choice) == pick("p3")
    assert fallback.current_belief is None


def test_publicly_indistinguishable_worlds_yield_identical_policy_output_and_telemetry() -> None:
    public_observation = _observation(own_role="lord")
    # Hidden assignments in two worlds are not fields of Observation; both
    # policies receive the same legal public value and no engine access.
    choice = ChoiceView(
        "options",
        "选择目标",
        options=(
            OptionView("p2", "目标一", action=_slash(PlayerId(1), PlayerId(2))),
            OptionView("p3", "目标二", action=_slash(PlayerId(1), PlayerId(3))),
        ),
    )
    first = BeliefStructuredPolicy()
    second = BeliefStructuredPolicy()
    assert run_policy(first, public_observation, _request(), choice) == run_policy(
        second, public_observation, _request(), choice
    )
    assert first.telemetry.to_dict() == second.telemetry.to_dict()
    assert first.current_belief is not None and second.current_belief is not None
    assert first.current_belief.marginals() == second.current_belief.marginals()
