"""Typed response likelihood cognition changes optional response decisions."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from sgs.contracts.choice import ChoiceView, OptionView
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import (
    DecisionContext,
    DecisionRequest,
    Observation,
    PlayerView,
)
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState, SkillGrant, ZoneKind, ZoneRef
from sgs.rules.authoring import BoundPlayer, General, Skill
from sgs.rules.domain import CardOperation, CardRequest, ResponsePurpose
from sgs.rules.domain.cardplay import CommittedCard
from sgs.rules.sdk import ContentBundle, ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.basic import EVADE
from sgs.rules.standard_military.observation import build_production_observation
from sgs.strategy.cognition import (
    CognitionContext,
    CognitionContribution,
    CognitionEstimate,
    CognitionQuery,
    ResponseLikelihoodQuery,
)
from sgs.strategy.policies import CognitiveStructuredPolicy
from sgs.strategy.sdk.oracle import PolicyDecisionOracle
from sgs.strategy.sdk.policy import run_policy
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime

P1, P2 = PlayerId(1), PlayerId(2)
RESPONSE_SKILL = SkillId("test.response-cognition.skill")


class _ResponseCognitionGeneral(General):
    id = "test.response-cognition.general"
    name = "response-cognition-general"
    faction = "test"
    max_health = 4

    cognition = Skill("响应认知", id=RESPONSE_SKILL)

    @cognition.active(when=lambda self: False, offer="仅在测试中供认知引用")
    async def never_offered(self: BoundPlayer) -> None:
        del self


def _response_bundle() -> ContentBundle:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.response-cognition",
            version="1",
            generals=(_ResponseCognitionGeneral,),
        ),
        digest="a" * 64,
    )
    return registry.resolve()


@dataclass(frozen=True, slots=True)
class _ResponseRun:
    committed: CommittedCard | None
    card: CardId
    runtime: GameRuntime
    recorder: MemoryRecorder
    policy: CognitiveStructuredPolicy
    state: GameState


def _contribution(*, healthy_score: float = 0.10) -> CognitionContribution:
    def evaluate(
        context: CognitionContext,
        query: CognitionQuery,
    ) -> CognitionEstimate | None:
        if not isinstance(query, ResponseLikelihoodQuery):
            return None
        if not context.has_visible_skill(query.responder, RESPONSE_SKILL):
            return None
        view = context.player(query.responder)
        if view is None:
            return None
        if query.purpose == "evade" and query.name == EVADE and query.operation == "play":
            score = healthy_score if view.health >= 4 else 0.9
            return CognitionEstimate(score, 0.8, "test public-health response estimate")
        return None

    return CognitionContribution(
        contribution_id="test.response-cognition",
        version="1",
        skill_id=RESPONSE_SKILL,
        evaluate=evaluate,
    )


def _production_response_run(
    *,
    health: int = 4,
    contributions: tuple[CognitionContribution, ...],
    threshold: float = 0.35,
) -> _ResponseRun:
    runtime, rules, recorder, ids = _runtime(
        {2: (EVADE,)},
        seats=(1, 2),
        triggers=RuleBook(_response_bundle()),
    )
    state = runtime.state
    state.players[P2].health = health
    state.players[P2].skills.append(SkillGrant(1, RESPONSE_SKILL))
    policy = CognitiveStructuredPolicy(
        contributions=contributions,
        response_accept_threshold=threshold,
    )
    runtime.observer = build_production_observation
    runtime._decision_oracle = PolicyDecisionOracle({P2: policy})
    enter_play(runtime, P1, 1)
    card = ids[2][0]
    request = CardRequest(
        player=P2,
        names=frozenset({EVADE}),
        operation=CardOperation.PLAY,
        prompt="是否打出一张【闪】？",
        options_prompt="请选择要打出的【闪】",
        label_prefix="打出",
        reason="test/response-cognition",
        purpose=ResponsePurpose.EVADE,
    )
    committed = drive(runtime, rules.context.request_card(request))
    return _ResponseRun(
        committed=committed,
        card=card,
        runtime=runtime,
        recorder=recorder,
        policy=policy,
        state=state,
    )


def test_low_response_probability_declines_while_high_probability_commits_real_card() -> None:
    declined = _production_response_run(
        health=4,
        contributions=(_contribution(healthy_score=0.10),),
    )
    assert declined.committed is None
    assert declined.state.hand(P2) == (declined.card,)
    assert declined.state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    rationale = declined.policy.telemetry.decisions[-1]
    assert rationale.covered
    assert "test.response-cognition@1" in rationale.sources
    assert rationale.fallback is None
    assert rationale.score_snapshot is None
    assert len(rationale.cognition_evidence) == 1
    evidence = rationale.cognition_evidence[0]
    assert evidence.query_kind == "ResponseLikelihoodQuery"
    assert evidence.source == "test.response-cognition@1"
    assert evidence.skill_id == str(RESPONSE_SKILL)
    assert evidence.score == 0.1 and evidence.confidence == 0.8
    assert evidence.reason == "test public-health response estimate"
    gate = rationale.response_gate
    assert gate is not None
    assert gate.mode == "cognition_threshold"
    assert gate.accepted is False
    assert gate.score == pytest.approx(0.1)
    assert gate.threshold == 0.35
    assert gate.sources == ("test.response-cognition@1",)
    assert gate.to_dict()["sources"] == ["test.response-cognition@1"]
    assert len(declined.recorder.records) > 0

    accepted = _production_response_run(
        health=2,
        contributions=(_contribution(healthy_score=0.10),),
    )
    assert accepted.committed is not None
    assert accepted.committed.logical.name == EVADE
    assert accepted.committed.logical.materials == (accepted.card,)
    assert accepted.state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (accepted.card,)
    assert accepted.state.hand(P2) == ()
    accepted_rationale = accepted.policy.telemetry.decisions[-1]
    assert accepted_rationale.covered
    assert "test.response-cognition@1" in accepted_rationale.sources
    assert [item.query_kind for item in accepted_rationale.cognition_evidence] == [
        "ResponseLikelihoodQuery"
    ]
    assert accepted_rationale.response_gate is not None
    assert accepted_rationale.response_gate.accepted is True
    assert accepted_rationale.response_gate.score == 0.9
    assert accepted_rationale.response_gate.threshold == 0.35


def test_response_contribution_is_optional_and_no_contribution_keeps_legal_baseline_accept() -> (
    None
):
    run = _production_response_run(
        health=4,
        contributions=(),
    )
    assert run.committed is not None
    assert run.committed.logical.materials == (run.card,)
    assert run.state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (run.card,)
    rationale = run.policy.telemetry.decisions[-1]
    assert not rationale.covered
    assert rationale.fallback == "no_cognitive_contribution"


def test_optional_response_without_structured_cards_is_not_treated_as_response() -> None:
    contribution = _contribution(healthy_score=0.10)
    policy = CognitiveStructuredPolicy(contributions=(contribution,))
    observation = Observation(
        observer=P1,
        turn=1,
        phase="play",
        active_player=P1,
        alive=(P1, P2),
        players=(
            PlayerView(P1, "one", 4, 4, True, 0, ()),
            PlayerView(P2, "two", 4, 4, True, 0, (), skills=(str(RESPONSE_SKILL),)),
        ),
    )
    request = DecisionRequest(
        DecisionContext(1, P1, "test.confirm", 1, "play"),
        "optional",
    )
    choice = ChoiceView(
        "optional",
        "是否确认？",
        children=(
            ChoiceView(
                "options",
                "确认",
                options=(OptionView("yes", "是"), OptionView("no", "否")),
            ),
        ),
    )
    selection = run_policy(policy, observation, request, choice)
    assert selection.kind == "some"
    assert not policy.telemetry.decisions[-1].covered


def test_response_likelihood_rejects_scores_outside_probability_range() -> None:
    bad = CognitionContribution(
        contribution_id="test.response-cognition.bad",
        version="1",
        skill_id=RESPONSE_SKILL,
        evaluate=lambda _context, query: (
            CognitionEstimate(1.2) if isinstance(query, ResponseLikelihoodQuery) else None
        ),
    )
    with pytest.raises(ValueError, match="within \\[0, 1\\]"):
        _production_response_run(
            health=4,
            contributions=(bad,),
        )


def test_response_threshold_is_validated() -> None:
    with pytest.raises(ValueError, match="threshold"):
        CognitiveStructuredPolicy(response_accept_threshold=True)
    with pytest.raises(ValueError, match="threshold"):
        CognitiveStructuredPolicy(response_accept_threshold=1.5)
