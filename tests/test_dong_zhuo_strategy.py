"""Authored strategy knowledge for the implemented part of Dong Zhuo's draft."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from experiments.original_designs.dong_zhuo import JIAN_JI, DongZhuo
from experiments.original_designs.dong_zhuo_strategy import (
    SGS_STRATEGY,
    DongZhuoRecommendedPolicy,
)
from sgs.contracts.action import UseCardActionView
from sgs.contracts.choice import ChoiceView, OptionView, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import (
    DecisionContext,
    DecisionRequest,
    Observation,
    PlayerView,
)
from sgs.rules.sdk.loader import ExtensionLoader
from sgs.simulation.production import (
    DevelopmentConfig,
    run_development_game,
    structured_policy_factory,
)
from sgs.strategy.content import StrategyBundle, StrategyLoader, seat_policy_factory
from sgs.strategy.policies import CognitiveStructuredPolicy
from sgs.strategy.sdk.policy import run_policy
from tests.test_trace_report import ROSTER

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
ROOT = Path(__file__).resolve().parents[1]
DONG_SOURCE = ROOT / "experiments" / "original_designs" / "dong_zhuo.py"
DONG_STRATEGY_SOURCE = ROOT / "experiments" / "original_designs" / "dong_zhuo_strategy.py"


def _request(*, decision_id: int = 1) -> DecisionRequest:
    return DecisionRequest(
        DecisionContext(decision_id, P1, "test.dong-zhuo-strategy", 1, "play"),
        "options",
    )


def _observation(
    *,
    p1_skills: tuple[str, ...] = (),
    p2_skills: tuple[str, ...] = (),
    p2_max_health: int = 4,
    p2_hand_count: int = 4,
    p3_max_health: int = 4,
    p3_hand_count: int = 4,
) -> Observation:
    return Observation(
        observer=P1,
        turn=1,
        phase="play",
        active_player=P1,
        alive=(P1, P2, P3),
        players=(
            PlayerView(P1, "seat-1", 2, 4, True, 0, (), skills=p1_skills),
            PlayerView(
                P2,
                "seat-2",
                2,
                p2_max_health,
                True,
                p2_hand_count,
                None,
                skills=p2_skills,
            ),
            PlayerView(
                P3,
                "seat-3",
                2,
                p3_max_health,
                True,
                p3_hand_count,
                None,
            ),
        ),
    )


def _slash(*, user: PlayerId, target: PlayerId) -> UseCardActionView:
    return UseCardActionView(
        user=int(user),
        name="杀",
        operation="use",
        materials=(),
        targets=(int(target),),
        selections=(),
        source_skill=None,
        source_instance=None,
        waivers=(),
    )


def test_strategy_loader_binds_dong_zhuo_cognition_and_recommendation() -> None:
    bundle = StrategyLoader().load_paths([DONG_STRATEGY_SOURCE])

    assert "diy.user-design.dong-zhuo.strategy==4#" in bundle.version
    manifest = bundle.manifest()
    assert manifest["contributions"] == [
        {
            "id": "diy.user_design.dong_zhuo.cross_skill.cognition",
            "version": "1",
            "general_id": DongZhuo.id,
        },
        {
            "id": "diy.user_design.dong_zhuo.jian_ji.cognition",
            "version": "2",
            "skill_id": str(JIAN_JI),
        },
    ]
    assert manifest["recommended_policies"] == [
        {
            "general_id": DongZhuo.id,
            "policy_id": DongZhuoRecommendedPolicy.policy_id,
            "version": "4",
        }
    ]
    recommendation = bundle.recommended_policy(DongZhuo.id)
    assert recommendation is not None
    policy = recommendation.create()
    assert type(policy).__name__ == "DongZhuoRecommendedPolicy"
    assert policy.policy_id == DongZhuoRecommendedPolicy.policy_id
    assert policy.version.startswith("4+8+10@")
    assert "+resource:sgs.public-resources@6#" in policy.version
    assert "+response_gate:0.35" in policy.version
    assert SGS_STRATEGY.name == "diy.user-design.dong-zhuo.strategy"
    bound = seat_policy_factory(
        bundle,
        general_ids_by_seat={P1: DongZhuo.id},
        fallback=structured_policy_factory,
    )("dong-recommendation", P1, 1)
    bound_source: Any = recommendation.create(bundle)
    assert bound.version == f"{bound_source.version}+bundle:{bundle.fingerprint[:12]}"


def test_generic_policy_uses_jian_ji_cognition_for_target_choice_and_ablation() -> None:
    bundle = StrategyLoader().load_paths([DONG_STRATEGY_SOURCE])
    ablated = StrategyBundle(
        packages=bundle.packages,
        contributions=(),
        recommendations=bundle.recommendations,
    )
    choice = ChoiceView(
        "options",
        "选择攻击目标",
        options=(
            OptionView(
                "higher",
                "体力上限高于使用者，僭极不禁止其响应",
                action=_slash(user=P1, target=P2),
            ),
            OptionView(
                "within",
                "体力上限不超过使用者，僭极禁止其响应",
                action=_slash(user=P1, target=P3),
            ),
        ),
    )
    observation = _observation(p1_skills=(str(JIAN_JI),), p2_max_health=5, p3_max_health=3)
    base = CognitiveStructuredPolicy()
    cognitive = CognitiveStructuredPolicy(bundle)
    removed = CognitiveStructuredPolicy(ablated)

    assert run_policy(base, observation, _request(), choice) == pick("higher")
    assert run_policy(cognitive, observation, _request(), choice) == pick("within")
    assert run_policy(removed, observation, _request(), choice) == pick("higher")

    rationale = cognitive.telemetry.decisions[-1]
    assert rationale.covered
    assert "diy.user_design.dong_zhuo.jian_ji.cognition@2" in rationale.sources
    assert any(
        item.query_kind == "TargetResponseQuery"
        and item.skill_id == str(JIAN_JI)
        and item.score == 0.0
        and "预期响应风险为零" in item.reason
        for item in rationale.cognition_evidence
    )

    without_skill = _observation(p2_max_health=5, p3_max_health=3)
    no_bundle_policy = CognitiveStructuredPolicy(bundle, resource_model=None)
    assert run_policy(no_bundle_policy, without_skill, _request(decision_id=2), choice) == pick(
        "higher"
    )
    assert no_bundle_policy.telemetry.decisions[-1].sources == ()


def test_generic_policy_recognizes_jian_ji_threat_on_another_player() -> None:
    bundle = StrategyLoader().load_paths([DONG_STRATEGY_SOURCE])
    choice = ChoiceView(
        "options",
        "选择目标",
        options=(
            OptionView("plain", "普通公开目标", action=_slash(user=P1, target=P3)),
            OptionView("jianji", "公开持有僭极的目标", action=_slash(user=P1, target=P2)),
        ),
    )
    observation = _observation(p2_skills=(str(JIAN_JI),))
    base = CognitiveStructuredPolicy(resource_model=None)
    cognitive = CognitiveStructuredPolicy(bundle, resource_model=None)

    assert run_policy(base, observation, _request(), choice) == pick("plain")
    assert run_policy(cognitive, observation, _request(), choice) == pick("jianji")
    evidence = cognitive.telemetry.decisions[-1].cognition_evidence
    threat = next(
        item
        for item in evidence
        if item.query_kind == "PlayerAssessmentQuery"
        and item.source == "diy.user_design.dong_zhuo.jian_ji.cognition@2"
    )
    assert threat.skill_id == str(JIAN_JI)
    assert threat.score == 2.7
    assert "2 名存活对手" in threat.reason


def test_dong_zhuo_recommended_strategy_runs_natural_production_game_and_replays() -> None:
    content = ExtensionLoader().load_paths([DONG_SOURCE])
    bundle = StrategyLoader().load_paths([DONG_STRATEGY_SOURCE])
    general_ids = {PlayerId(seat): DongZhuo.id for seat in range(1, 9)}
    recommending = seat_policy_factory(
        bundle,
        general_ids_by_seat=general_ids,
        fallback=structured_policy_factory,
    )
    created: dict[PlayerId, Any] = {}

    def capturing(game_id: str, player: PlayerId, seed: int) -> Any:
        policy = recommending(game_id, player, seed)
        created[player] = policy
        return policy

    config = DevelopmentConfig(
        seed=3,
        game_id="dong-zhuo-recommended-production",
        max_phases=24,
        max_actions=120,
        roles=ROSTER,
        generals=("董卓",) * 8,
    )
    run = run_development_game(config, capturing, content=content)
    assert run.status in {"capped", "development-terminal"}
    assert all(record.accepted for record in run.trace.decisions)
    assert all(
        version.startswith("diy.user-design.dong-zhuo.recommended@4+8+10@")
        and version.endswith(f"+bundle:{bundle.fingerprint[:12]}")
        for version in run.trace.policies.values()
    )
    assert any(
        item.source == "diy.user_design.dong_zhuo.jian_ji.cognition@2"
        for policy in created.values()
        for rationale in policy.telemetry.decisions
        for item in rationale.cognition_evidence
    )
    assert any(
        item.source == "diy.user_design.dong_zhuo.cross_skill.cognition@1"
        and item.skill_id is None
        and item.general_id == DongZhuo.id
        for policy in created.values()
        for rationale in policy.telemetry.decisions
        for item in rationale.cognition_evidence
    )
    replayed = run_development_game(config, capturing, content=content, replay=run.trace)
    assert replayed.trace == run.trace
