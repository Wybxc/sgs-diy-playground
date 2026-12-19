"""Skill-authored public behavior cognition updates only observer-visible beliefs."""

from __future__ import annotations

import pytest

from sgs.contracts.action import ActionView
from sgs.contracts.choice import ChoiceView, OptionView, pick
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.observation import (
    DecisionContext,
    DecisionRequest,
    Observation,
    PlayerView,
    PublicEvent,
)
from sgs.strategy.cognition import (
    BehaviorEvidenceEstimate,
    BehaviorSignalQuery,
    CognitionContext,
    CognitionContribution,
    CognitionEngine,
    CognitionEstimate,
    CognitionQuery,
)
from sgs.strategy.policies import BeliefStructuredPolicy
from sgs.strategy.sdk.policy import run_policy

SEATS = tuple(PlayerId(seat) for seat in range(1, 9))
P1, P2, P3 = SEATS[:3]
BEHAVIOR_SKILL = SkillId("test.author-behavior.skill")


def _observation(
    events: tuple[PublicEvent, ...],
    *,
    p2_skills: tuple[str, ...],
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
            own_role="lord" if player == P1 else None,
            skills=p2_skills if player == P2 else (),
        )
        for player in SEATS
    )
    return Observation(
        observer=P1,
        turn=1,
        phase="play",
        active_player=P1,
        alive=SEATS,
        players=players,
        public_events=events,
    )


def _request(decision_id: int) -> DecisionRequest:
    return DecisionRequest(
        DecisionContext(
            decision_id=decision_id,
            player=P1,
            reason="test.author-behavior-decision",
            turn=1,
            phase="play",
        ),
        "options",
    )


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


def _choice() -> ChoiceView:
    return ChoiceView(
        "options",
        "choose target",
        options=(
            OptionView("p3", "seat 3", action=_slash(P3)),
            OptionView("p2", "seat 2", action=_slash(P2)),
        ),
    )


def _behavior_contribution() -> CognitionContribution:
    def evaluate(
        context: CognitionContext,
        query: CognitionQuery,
    ) -> BehaviorEvidenceEstimate | None:
        if not isinstance(query, BehaviorSignalQuery):
            return None
        if query.event.kind != "card_committed" or query.event.targets != (P1,):
            return None
        if not context.has_visible_skill(query.player, BEHAVIOR_SKILL):
            return None
        return BehaviorEvidenceEstimate(
            role_rates={
                "lord": 0.02,
                "loyalist": 0.12,
                "rebel": 0.82,
                "renegade": 0.45,
            },
            peer_baseline=0.25,
            smoothing=0.001,
            reason="test authored public behavior",
        )

    return CognitionContribution(
        contribution_id="test.author-behavior",
        version="1",
        skill_id=BEHAVIOR_SKILL,
        evaluate=evaluate,
    )


def test_authored_behavior_updates_future_public_events_and_respects_revocation() -> None:
    contribution = _behavior_contribution()
    policy = BeliefStructuredPolicy(
        contributions=(contribution,),
        behavior_models=(),
    )
    baseline = PublicEvent(10, "card_committed", P2, (P1,), "")
    first = _observation((baseline,), p2_skills=(str(BEHAVIOR_SKILL),))

    assert run_policy(policy, first, _request(1), _choice()) == pick("p3")
    assert policy.current_belief is not None
    assert policy.current_belief.evidence == ()

    observed = PublicEvent(11, "card_committed", P2, (P1,), "")
    second = _observation((baseline, observed), p2_skills=(str(BEHAVIOR_SKILL),))
    assert run_policy(policy, second, _request(2), _choice()) == pick("p2")
    belief = policy.current_belief
    assert belief is not None
    [applied] = [
        item for item in belief.evidence if item.evidence.source == "test.author-behavior@1"
    ]
    assert applied.evidence.actor == P2
    assert applied.evidence.public_event_sequence == observed.sequence
    assert applied.evidence.reason == "test authored public behavior"
    assert belief.probability(P2, "rebel") > 4 / 7
    assert "identity-evidence:test.author-behavior@1" in policy.telemetry.decisions[-1].sources

    after_revoke = PublicEvent(12, "card_committed", P2, (P1,), "")
    third = _observation(
        (baseline, observed, after_revoke),
        p2_skills=(),
    )
    run_policy(policy, third, _request(3), _choice())
    later_belief = policy.current_belief
    assert later_belief is not None
    assert [
        item.evidence.public_event_sequence
        for item in later_belief.evidence
        if item.evidence.source == "test.author-behavior@1"
    ] == [observed.sequence]


def test_behavior_cognition_requires_legal_public_event_and_typed_result() -> None:
    contribution = _behavior_contribution()
    engine = CognitionEngine((contribution,))
    observed = PublicEvent(13, "card_committed", P2, (P1,), "")
    observation = _observation((observed,), p2_skills=(str(BEHAVIOR_SKILL),))
    context = CognitionContext(observation, _request(1).context)
    with pytest.raises(ValueError, match="legal public history"):
        engine.behavior_evidence(
            context,
            PublicEvent(14, "card_committed", P2, (P1,), ""),
        )
    with pytest.raises(ValueError, match="behavior_evidence"):
        engine.assess(context, BehaviorSignalQuery(P2, observed))

    wrong = CognitionContribution(
        contribution_id="test.author-behavior.wrong-type",
        version="1",
        skill_id=BEHAVIOR_SKILL,
        evaluate=lambda _context, query: (
            CognitionEstimate(0.8) if isinstance(query, BehaviorSignalQuery) else None
        ),
    )
    with pytest.raises(TypeError, match="BehaviorEvidenceEstimate"):
        CognitionEngine((wrong,)).behavior_evidence(context, observed)
    with pytest.raises(ValueError, match="role_rates"):
        BehaviorEvidenceEstimate(role_rates={})
    with pytest.raises(ValueError, match="within \\[0, 1\\]"):
        BehaviorEvidenceEstimate(role_rates={"rebel": 1.2})
