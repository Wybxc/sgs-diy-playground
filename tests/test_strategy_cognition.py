"""Strategy packages, public cognition, dynamic skill grants, and policy isolation."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from experiments.original_designs.cao_cao import MOU_CI, CaoCao
from experiments.original_designs.cao_cao_strategy import (
    SGS_STRATEGY,
    CaoCaoRecommendedPolicy,
)
from experiments.original_designs.guo_jia import SHENG_LUN, YI_JI
from sgs.contracts.action import ActionView, UseActiveActionView
from sgs.contracts.cards import CardKind
from sgs.contracts.choice import ChoiceView, OptionView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import (
    DecisionContext,
    DecisionRequest,
    Observation,
    PlayerView,
    VisibleCard,
)
from sgs.rules.sdk import RuleBook
from sgs.rules.sdk.loader import ExtensionLoader
from sgs.rules.standard_military.loop import PLAY_ACTION_REASON
from sgs.rules.standard_military.observation import build_production_observation
from sgs.simulation.production import (
    DevelopmentConfig,
    run_development_game,
    structured_policy_factory,
    uniform_policy_factory,
)
from sgs.strategy.cognition import (
    ActionValueQuery,
    CognitionContext,
    CognitionContribution,
    CognitionEngine,
    CognitionEstimate,
    CognitionQuery,
    PlayerAssessmentQuery,
    TargetValueQuery,
)
from sgs.strategy.content import (
    RecommendedPolicy,
    StrategyBundle,
    StrategyContentError,
    StrategyLoader,
    StrategyLoadError,
    StrategyPackage,
    StrategyPackagePin,
    StrategyRegistry,
    seat_policy_factory,
)
from sgs.strategy.policies import (
    CognitiveStructuredPolicy,
)
from sgs.strategy.sdk.policy import run_policy
from tests.helpers import ScriptedPolicy, drive
from tests.test_standard_military_basic_rules import _runtime
from tests.test_trace_report import ROSTER

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
ROOT = Path(__file__).resolve().parents[1]
CAO_SOURCE = ROOT / "experiments" / "original_designs" / "cao_cao.py"
CAO_STRATEGY_SOURCE = ROOT / "experiments" / "original_designs" / "cao_cao_strategy.py"
GUO_SOURCE = ROOT / "experiments" / "original_designs" / "guo_jia.py"
GUO_STRATEGY_SOURCE = ROOT / "experiments" / "original_designs" / "guo_jia_strategy.py"
DONG_SOURCE = ROOT / "experiments" / "original_designs" / "dong_zhuo.py"


def _request(*, decision_id: int = 1, state: str = PLAY_ACTION_REASON) -> DecisionRequest:
    return DecisionRequest(
        DecisionContext(
            decision_id=decision_id,
            player=P1,
            reason=state,
            turn=1,
            phase="play",
        ),
        "options",
    )


def _observation(
    *,
    p1_skills: tuple[str, ...] = (),
    p1_hand: tuple[VisibleCard, ...] = (),
    p2_skills: tuple[str, ...] = (),
    p3_skills: tuple[str, ...] = (),
    p1_equipment: tuple[VisibleCard, ...] = (),
    p2_equipment: tuple[VisibleCard, ...] = (),
    p2_name: str = "two",
    p3_name: str = "three",
) -> Observation:
    return Observation(
        observer=P1,
        turn=1,
        phase="play",
        active_player=P1,
        alive=(P1, P2, P3),
        players=(
            PlayerView(
                P1,
                "one",
                4,
                4,
                True,
                len(p1_hand),
                p1_hand,
                equipment=p1_equipment,
                skills=p1_skills,
            ),
            PlayerView(
                P2,
                p2_name,
                4,
                4,
                True,
                1,
                None,
                equipment=p2_equipment,
                skills=p2_skills,
            ),
            PlayerView(
                P3,
                p3_name,
                4,
                4,
                True,
                1,
                None,
                equipment=(),
                skills=p3_skills,
            ),
        ),
    )


def _use_card(
    name: str,
    *,
    user: PlayerId = P1,
    targets: tuple[PlayerId, ...],
    source_skill: str | None = None,
    zone: str = "hand",
) -> ActionView:
    return ActionView(
        "use_card",
        (
            ("user", int(user)),
            ("name", name),
            ("operation", "use"),
            (
                "materials",
                [
                    {
                        "id": 1,
                        "name": name,
                        "suit": "club",
                        "rank": 2,
                        "zone": zone,
                    }
                ],
            ),
            ("targets", [int(target) for target in targets]),
            ("selections", []),
            ("source_skill", source_skill),
            ("source_instance", 1 if source_skill is not None else None),
            ("waivers", []),
        ),
    )


def _select_card(name: str, *, zone: str, intent: str = "discard") -> ActionView:
    return ActionView(
        "select_card",
        (
            ("visibility", "own"),
            ("zone", zone),
            ("intent", intent),
            ("card", {"name": name, "suit": "club", "rank": 2}),
        ),
    )


def test_strategy_loader_binds_cao_package_manifest_and_recommendation() -> None:
    bundle = StrategyLoader().load_paths([CAO_STRATEGY_SOURCE])

    assert "diy.user-design.cao-cao.strategy==7#" in bundle.version
    assert len(bundle.fingerprint) == 64
    manifest = bundle.manifest()
    assert manifest["contributions"] == [
        {
            "id": "diy.user_design.cao_cao.mou_ci.cognition",
            "version": "3",
            "skill_id": str(MOU_CI),
        }
    ]
    assert manifest["recommended_policies"] == [
        {
            "general_id": "diy.user_design.cao_cao",
            "policy_id": "diy.user-design.cao-cao.recommended",
            "version": "6",
        }
    ]
    recommendation = bundle.recommended_policy("diy.user_design.cao_cao")
    assert recommendation is not None
    first = recommendation.create()
    second = recommendation.create()
    assert type(first).__name__ == "CaoCaoRecommendedPolicy"
    assert type(second).__name__ == "CaoCaoRecommendedPolicy"
    assert first is not second
    assert first.policy_id == "diy.user-design.cao-cao.recommended"
    assert first.version.startswith("6+8+10@")
    assert "+resource:sgs.public-resources@6#" in first.version
    assert "+survival:30+response_gate:0.35+" in first.version
    assert "+behavior:" in first.version
    assert "+threat:sgs.public-threat@2#" in first.version
    assert first.version.endswith("+identity_weight:18")
    direct = CaoCaoRecommendedPolicy()
    assert (direct.policy_id, direct.version) == (
        first.policy_id,
        first.version,
    )
    factory = seat_policy_factory(
        bundle,
        general_ids_by_seat={P1: "diy.user_design.cao_cao"},
        fallback=structured_policy_factory,
    )
    bound = factory("bound-recommendation", P1, 1)
    bound_source: Any = recommendation.create(bundle)
    assert bound.policy_id == first.policy_id
    assert bound.version == f"{bound_source.version}+bundle:{bundle.fingerprint[:12]}"
    other_bundle = StrategyBundle(
        packages=(StrategyPackagePin("diy.user-design.cao-cao.strategy", "4", "0" * 64),),
        contributions=bundle.contributions,
        recommendations=bundle.recommendations,
    )
    other_bound = seat_policy_factory(
        other_bundle,
        general_ids_by_seat={P1: "diy.user_design.cao_cao"},
        fallback=structured_policy_factory,
    )("bound-recommendation", P1, 1)
    assert other_bound.version != bound.version
    assert SGS_STRATEGY.name == "diy.user-design.cao-cao.strategy" and SGS_STRATEGY.version == "7"


def test_recommended_policy_consumes_and_can_ablate_cognition_from_bundle() -> None:
    content = ExtensionLoader().load_paths([CAO_SOURCE])
    bundle = StrategyLoader().load_paths([CAO_STRATEGY_SOURCE])
    ablated = StrategyBundle(
        packages=bundle.packages,
        contributions=(),
        recommendations=bundle.recommendations,
    )
    recommendation = bundle.recommended_policy(CaoCao.id)
    assert recommendation is not None
    active: Any = recommendation.create(bundle)
    removed: Any = recommendation.create(ablated)
    assert type(active).__name__ == type(removed).__name__ == "CaoCaoRecommendedPolicy"
    assert [item.source for item in active.contributions] == [
        "diy.user_design.cao_cao.mou_ci.cognition@3"
    ]
    assert removed.contributions == ()
    assert active.version != removed.version

    general_ids = {PlayerId(seat): CaoCao.id for seat in range(1, 9)}
    bound_factory = seat_policy_factory(
        ablated,
        general_ids_by_seat=general_ids,
        fallback=structured_policy_factory,
    )
    created: dict[PlayerId, Any] = {}

    def factory(game_id: str, player: PlayerId, seed: int) -> Any:
        policy = bound_factory(game_id, player, seed)
        created[player] = policy
        return policy

    run = run_development_game(
        DevelopmentConfig(
            seed=3,
            game_id="strategy-recommended-cognition-ablation",
            max_phases=24,
            max_actions=120,
            roles=ROSTER,
            policy="structured",
            generals=("曹操",) * 8,
        ),
        factory,
        content=content,
    )

    assert run.status in {"capped", "development-terminal"}
    assert all(record.accepted for record in run.trace.decisions)
    assert all(policy.contributions == () for policy in created.values())
    assert all(
        not source.startswith("diy.user_design.cao_cao.mou_ci.cognition@3")
        for policy in created.values()
        for rationale in policy.telemetry.decisions
        for source in rationale.sources
    )
    assert all(
        version.startswith("diy.user-design.cao-cao.recommended@6+8+10@")
        and f"+bundle:{ablated.fingerprint[:12]}" in version
        for version in run.trace.policies.values()
    )


def test_generic_policy_uses_authored_active_skill_action_cognition() -> None:
    def evaluate(
        context: CognitionContext,
        query: CognitionQuery,
    ) -> CognitionEstimate | None:
        del context
        if not isinstance(query, ActionValueQuery):
            return None
        action = query.action
        if isinstance(action, UseActiveActionView) and action.skill == str(MOU_CI):
            return CognitionEstimate(42.0, 0.9, "authored active offer preference")
        return None

    contribution = CognitionContribution(
        contribution_id="test.active-offer",
        version="1",
        skill_id=MOU_CI,
        evaluate=evaluate,
    )
    observation = _observation(p1_skills=(str(MOU_CI),))
    choice = ChoiceView(
        "options",
        "选择出牌阶段动作",
        options=(
            OptionView(
                "other",
                "主动甲",
                action=UseActiveActionView(
                    player=int(P1),
                    skill="test.other-active",
                    instance=1,
                    offer_key="other",
                ),
            ),
            OptionView(
                "mou",
                "主动乙",
                action=UseActiveActionView(
                    player=int(P1),
                    skill=str(MOU_CI),
                    instance=1,
                    offer_key="mou",
                ),
            ),
        ),
    )
    assert run_policy(CognitiveStructuredPolicy(), observation, _request(), choice) == pick("other")
    policy = CognitiveStructuredPolicy(contributions=(contribution,))
    assert run_policy(policy, observation, _request(decision_id=2), choice) == pick("mou")
    evidence = policy.telemetry.decisions[-1].cognition_evidence
    assert any(
        item.query_kind == "ActionValueQuery"
        and item.source == "test.active-offer@1"
        and item.score == 42.0
        and item.reason == "authored active offer preference"
        for item in evidence
    )


def test_policy_telemetry_separates_selected_unknown_action_kinds_from_fallback() -> None:
    observation = _observation()
    policy = CognitiveStructuredPolicy(resource_model=None)
    custom_choice = ChoiceView(
        "options",
        "选择行动",
        options=(
            OptionView(
                "end",
                "结束出牌",
                action=ActionView("end_play", (("player", int(P1)),)),
            ),
            OptionView(
                "ritual",
                "原创仪式",
                action=ActionView("diy_ritual", (("player", int(P1)),)),
            ),
        ),
    )
    assert run_policy(
        policy,
        observation,
        _request(decision_id=21),
        custom_choice,
    ) == pick("ritual")
    first = policy.telemetry.decisions[-1]
    assert first.unknown_action_kinds == ("diy_ritual",)
    assert not first.covered
    assert first.fallback == "no_cognitive_contribution"

    mixed_choice = ChoiceView(
        "options",
        "选择行动",
        options=(
            OptionView(
                "slash",
                "使用杀",
                action=_use_card("杀", targets=(P2,)),
            ),
            OptionView(
                "ritual",
                "原创仪式",
                action=ActionView("diy_ritual", (("player", int(P1)),)),
            ),
        ),
    )
    assert run_policy(
        policy,
        observation,
        _request(decision_id=22),
        mixed_choice,
    ) == pick("slash")
    assert policy.telemetry.decisions[-1].unknown_action_kinds == ()
    telemetry = policy.telemetry
    assert telemetry.unknown_selected_decisions == 1
    assert telemetry.unknown_selected_rate == 0.5
    assert telemetry.unknown_action_kind_counts == {"diy_ritual": 1}
    serialized = telemetry.to_dict()
    assert serialized["unknown_selected_decisions"] == 1
    assert serialized["unknown_selected_rate"] == 0.5
    assert serialized["unknown_action_kind_counts"] == {"diy_ritual": 1}
    assert serialized["decisions"][0]["unknown_action_kinds"] == ["diy_ritual"]
    assert serialized["decisions"][1]["unknown_action_kinds"] == []


def test_author_survival_cognition_increases_own_defensive_card_retention() -> None:
    skill = SkillId("test.author-survival.skill")

    def contribution_with(risk: float) -> CognitionContribution:
        def evaluate(
            context: CognitionContext,
            query: CognitionQuery,
        ) -> CognitionEstimate | None:
            if (
                isinstance(query, PlayerAssessmentQuery)
                and query.dimension == "survival"
                and context.has_visible_skill(query.player, skill)
            ):
                return CognitionEstimate(risk, 0.8, "authored survival exposure")
            return None

        return CognitionContribution(
            contribution_id="test.author-survival",
            version="1",
            skill_id=skill,
            evaluate=evaluate,
        )

    observation = _observation(p1_skills=(str(skill),))
    choice = ChoiceView(
        "subset",
        "选择保留与弃置",
        options=(
            OptionView(
                "nullify",
                "无懈可击",
                action=_select_card("无懈可击", zone="hand"),
            ),
            OptionView("slash", "杀", action=_select_card("杀", zone="hand")),
        ),
        minimum=1,
        maximum=1,
    )
    baseline = CognitiveStructuredPolicy(resource_model=None)
    assert run_policy(baseline, observation, _request(), choice) == Selection(
        "list", items=(pick("nullify"),)
    )
    low_risk = CognitiveStructuredPolicy(
        contributions=(contribution_with(0.1),),
        resource_model=None,
    )
    assert run_policy(low_risk, observation, _request(), choice) == Selection(
        "list", items=(pick("nullify"),)
    )
    high_risk = CognitiveStructuredPolicy(
        contributions=(contribution_with(0.9),),
        resource_model=None,
    )
    assert run_policy(high_risk, observation, _request(), choice) == Selection(
        "list", items=(pick("slash"),)
    )
    rationale = high_risk.telemetry.decisions[-1]
    assert rationale.covered
    assert rationale.sources == ("test.author-survival@1",)
    assert any(
        item.query_kind == "PlayerAssessmentQuery"
        and item.source == "test.author-survival@1"
        and item.skill_id == str(skill)
        and item.score == 0.9
        and item.confidence == 0.8
        and item.reason == "authored survival exposure"
        for item in rationale.cognition_evidence
    )


def test_survival_cognition_rejects_out_of_range_risk_and_weight() -> None:
    observation = _observation(p1_skills=(str(MOU_CI),))
    choice = ChoiceView(
        "subset",
        "选择弃置牌",
        options=(
            OptionView(
                "nullify",
                "无懈可击",
                action=_select_card("无懈可击", zone="hand"),
            ),
        ),
        minimum=1,
        maximum=1,
    )
    contribution = CognitionContribution(
        contribution_id="test.author-survival.invalid",
        version="1",
        skill_id=MOU_CI,
        evaluate=lambda _context, query: (
            CognitionEstimate(1.2)
            if isinstance(query, PlayerAssessmentQuery) and query.dimension == "survival"
            else None
        ),
    )
    policy = CognitiveStructuredPolicy(
        contributions=(contribution,),
        resource_model=None,
    )
    with pytest.raises(ValueError, match=r"survival assessment.*within \[0, 1\]"):
        run_policy(policy, observation, _request(), choice)
    with pytest.raises(ValueError, match="survival_retention_weight"):
        CognitiveStructuredPolicy(survival_retention_weight=True)
    with pytest.raises(ValueError, match="survival_retention_weight"):
        CognitiveStructuredPolicy(survival_retention_weight=101)


def test_multiple_survival_cognitions_compose_as_weighted_probability() -> None:
    first_skill = SkillId("test.author-survival.first")
    second_skill = SkillId("test.author-survival.second")

    def contribution(
        contribution_id: str,
        skill: SkillId,
        *,
        risk: float,
        confidence: float,
    ) -> CognitionContribution:
        def evaluate(
            context: CognitionContext,
            query: CognitionQuery,
        ) -> CognitionEstimate | None:
            if (
                isinstance(query, PlayerAssessmentQuery)
                and query.dimension == "survival"
                and context.has_visible_skill(query.player, skill)
            ):
                return CognitionEstimate(risk, confidence, contribution_id)
            return None

        return CognitionContribution(
            contribution_id=contribution_id,
            version="1",
            skill_id=skill,
            evaluate=evaluate,
        )

    observation = _observation(p1_skills=(str(first_skill), str(second_skill)))
    request = _request(decision_id=7)
    engine = CognitionEngine(
        (
            contribution("test.survival.first", first_skill, risk=1.0, confidence=0.75),
            contribution("test.survival.second", second_skill, risk=0.8, confidence=0.25),
        )
    )
    assessment = engine.assess(
        CognitionContext(observation, request.context),
        PlayerAssessmentQuery(P1, "survival"),
    )

    assert assessment.covered
    score = assessment.score
    assert score is not None
    assert score == pytest.approx(0.95)
    assert 0.0 <= score <= 1.0
    assert assessment.sources == ("test.survival.first@1", "test.survival.second@1")

    policy = CognitiveStructuredPolicy(
        contributions=engine.contributions,
        resource_model=None,
    )
    choice = ChoiceView(
        "subset",
        "选择弃置牌",
        options=(
            OptionView("nullify", "无懈可击", action=_select_card("无懈可击", zone="hand")),
            OptionView("slash", "杀", action=_select_card("杀", zone="hand")),
        ),
        minimum=1,
        maximum=1,
    )
    selected = run_policy(policy, observation, request, choice)
    assert selected == Selection("list", items=(pick("slash"),))
    telemetry = policy.telemetry.decisions[-1]
    assert telemetry.sources == (
        "test.survival.first@1",
        "test.survival.second@1",
    )
    assert [
        (item.source, item.score, item.confidence) for item in telemetry.cognition_evidence
    ] == [
        ("test.survival.first@1", 1.0, 0.75),
        ("test.survival.second@1", 0.8, 0.25),
    ]


def test_generic_policy_uses_mou_ci_cognition_for_targets_materials_and_conversion() -> None:
    bundle = StrategyLoader().load_paths([CAO_STRATEGY_SOURCE])
    base = CognitiveStructuredPolicy()
    cognitive = CognitiveStructuredPolicy(bundle)
    armor = VisibleCard(CardId(11), "八卦阵", "spade", 2)
    observation = _observation(
        p1_skills=(str(MOU_CI),),
        p2_skills=(str(MOU_CI),),
        p1_equipment=(armor,),
        p2_equipment=(armor,),
    )

    target_choice = ChoiceView(
        "options",
        "任意提示文字",
        options=(
            OptionView(
                "safe",
                "普通目标",
                action=_use_card("杀", targets=(P3,)),
            ),
            OptionView(
                "armed",
                "公开装备的谋刺角色",
                action=_use_card("杀", targets=(P2,)),
            ),
        ),
    )
    base_target = run_policy(base, observation, _request(decision_id=1), target_choice)
    cognitive_target = run_policy(cognitive, observation, _request(decision_id=1), target_choice)
    assert base_target == pick("safe")
    assert cognitive_target == pick("armed")

    retention_choice = ChoiceView(
        "subset",
        "选择弃置牌",
        options=(
            OptionView(
                "equipment",
                "装备区",
                action=_select_card("杀", zone="equipment"),
            ),
            OptionView(
                "hand",
                "手牌",
                action=_select_card("杀", zone="hand"),
            ),
        ),
        minimum=1,
        maximum=1,
    )
    base_retention = run_policy(base, observation, _request(decision_id=2), retention_choice)
    cognitive_retention = run_policy(
        cognitive, observation, _request(decision_id=2), retention_choice
    )
    assert base_retention == Selection("list", items=(pick("equipment"),))
    assert cognitive_retention == Selection("list", items=(pick("hand"),))

    conversion_choice = ChoiceView(
        "options",
        "选择出牌",
        options=(
            OptionView(
                "normal",
                "普通杀",
                action=_use_card("杀", targets=(P3,)),
            ),
            OptionView(
                "converted",
                "谋刺转化",
                action=_use_card(
                    "杀",
                    targets=(P3,),
                    source_skill=str(MOU_CI),
                    zone="equipment",
                ),
            ),
        ),
    )
    base_conversion = run_policy(base, observation, _request(decision_id=3), conversion_choice)
    cognitive_conversion = run_policy(
        cognitive, observation, _request(decision_id=3), conversion_choice
    )
    assert base_conversion == pick("normal")
    assert cognitive_conversion == pick("converted")
    telemetry = cognitive.telemetry
    assert telemetry.total_decisions == 3
    assert telemetry.covered_decisions == 3
    assert telemetry.uncovered_rate == 0.0
    assert telemetry.fallback_counts == {}
    assert all(
        "diy.user_design.cao_cao.mou_ci.cognition@3" in item.sources for item in telemetry.decisions
    )
    target_evidence = telemetry.decisions[0].cognition_evidence
    assert any(
        item.query_kind == "TargetValueQuery"
        and item.source == "diy.user_design.cao_cao.mou_ci.cognition@3"
        and item.skill_id == str(MOU_CI)
        and item.score == 1.5
        and item.confidence == 0.6
        and "当前可见装备牌" in item.reason
        for item in target_evidence
    )
    assert telemetry.decisions[1].cognition_evidence
    assert all(
        item.query_kind == "CardValueQuery" and "可见装备牌可能作为额外攻击材料" in item.reason
        for item in telemetry.decisions[1].cognition_evidence
    )
    plain = ChoiceView(
        "options",
        "普通确认",
        options=(OptionView("yes", "是"), OptionView("no", "否")),
    )
    fallback_policy = CognitiveStructuredPolicy()
    assert run_policy(fallback_policy, _observation(), _request(decision_id=9), plain) == pick(
        "yes"
    )
    fallback = fallback_policy.telemetry
    assert fallback.covered_decisions == 0
    assert fallback.uncovered_rate == 1.0
    assert fallback.fallback_counts == {"no_cognitive_contribution": 1}
    json_like = telemetry.to_dict()
    assert json_like["total_decisions"] == 3
    assert json_like["decisions"][0]["cognition_evidence"][0]["source"].endswith(
        "mou_ci.cognition@3"
    )


def test_mou_ci_cognition_reads_visible_hand_equipment_without_inferring_hidden_cards() -> None:
    bundle = StrategyLoader().load_paths([CAO_STRATEGY_SOURCE])
    armor = VisibleCard(CardId(11), "八卦阵", "spade", 2, kind=CardKind.EQUIPMENT)
    wine = VisibleCard(CardId(12), "酒", "spade", 3, kind=CardKind.BASIC)
    observation = _observation(
        p1_skills=(str(MOU_CI),),
        p2_skills=(str(MOU_CI),),
        p1_hand=(armor, wine),
    )
    policy = CognitiveStructuredPolicy(bundle, resource_model=None)
    choice = ChoiceView(
        "subset",
        "选择弃置一张手牌",
        options=(
            OptionView(
                "armor",
                "手牌中的装备牌",
                action=_select_card("八卦阵", zone="hand"),
            ),
            OptionView(
                "wine",
                "基本牌",
                action=_select_card("酒", zone="hand"),
            ),
        ),
        minimum=1,
        maximum=1,
    )

    selected = run_policy(policy, observation, _request(decision_id=1), choice)

    assert selected == Selection("list", items=(pick("wine"),))
    rationale = policy.telemetry.decisions[-1]
    assert any(
        item.query_kind == "CardValueQuery"
        and item.source == "diy.user_design.cao_cao.mou_ci.cognition@3"
        and "可见装备牌可能作为额外攻击材料" in item.reason
        for item in rationale.cognition_evidence
    )

    context = CognitionContext(observation, _request(decision_id=2).context)
    engine = bundle.cognition_engine()
    own_threat = engine.assess(context, PlayerAssessmentQuery(P1, "threat"))
    hidden_threat = engine.assess(context, PlayerAssessmentQuery(P2, "threat"))
    assert next(view for view in observation.players if view.id == P2).hand is None
    assert own_threat.covered and own_threat.score == pytest.approx(3.6)
    assert hidden_threat.covered and hidden_threat.score == pytest.approx(0.8)


def test_generic_target_threat_bias_respects_card_polarity_and_author_override() -> None:
    skill = SkillId("test.target-polarity.skill")
    observation = _observation(p2_skills=(str(skill),))

    def evaluate(
        context: CognitionContext,
        query: CognitionQuery,
    ) -> CognitionEstimate | None:
        if not isinstance(query, PlayerAssessmentQuery):
            return None
        if not context.has_visible_skill(query.player, skill):
            return None
        if query.player != P2:
            return None
        return CognitionEstimate(5.0 if query.dimension == "threat" else 4.0, 0.9)

    threat = CognitionContribution(
        contribution_id="test.target-polarity.threat",
        version="1",
        skill_id=skill,
        evaluate=evaluate,
    )
    explicit_target = CognitionContribution(
        contribution_id="test.target-polarity.explicit",
        version="1",
        skill_id=skill,
        evaluate=lambda context, query: (
            CognitionEstimate(3.0, 0.9, "author-selected target value")
            if isinstance(query, TargetValueQuery)
            and query.target == P2
            and context.has_visible_skill(P2, skill)
            else None
        ),
    )

    def choice_for(name: str) -> ChoiceView:
        return ChoiceView(
            "options",
            "选择目标",
            options=(
                OptionView("p3", "默认目标", action=_use_card(name, targets=(P3,))),
                OptionView("p2", "高威胁目标", action=_use_card(name, targets=(P2,))),
            ),
        )

    threat_policy = CognitiveStructuredPolicy(
        contributions=(threat,),
        resource_model=None,
    )
    assert run_policy(
        threat_policy,
        observation,
        _request(decision_id=11),
        choice_for("杀"),
    ) == pick("p2")
    assert run_policy(
        threat_policy,
        observation,
        _request(decision_id=12),
        choice_for("桃"),
    ) == pick("p3")
    assert run_policy(
        threat_policy,
        observation,
        _request(decision_id=13),
        choice_for("原创秘牌"),
    ) == pick("p3")

    explicit_policy = CognitiveStructuredPolicy(
        contributions=(explicit_target,),
        resource_model=None,
    )
    assert run_policy(
        explicit_policy,
        observation,
        _request(decision_id=14),
        choice_for("原创秘牌"),
    ) == pick("p2")


def test_dynamic_visible_sheng_lun_grant_updates_cognition_not_general_name() -> None:
    rules = RuleBook(ExtensionLoader().load_paths([GUO_SOURCE]))
    runtime, _rules, _recorder, _ids = _runtime(
        {1: (), 2: (), 3: ()},
        seats=(1, 2, 3),
        policies={P1: ScriptedPolicy(lambda *_args: pick("unused"))},
        triggers=rules,
    )
    state = runtime.state
    state.players[P2].name = "郭嘉"
    state.players[P3].name = "郭嘉"
    bundle = StrategyLoader().load_paths([GUO_STRATEGY_SOURCE])
    engine = CognitionEngine(bundle.contributions)
    request = _request()
    choice = ChoiceView(
        "options",
        "选择目标",
        options=(
            OptionView(
                "no_skill",
                "同名但无可见技能",
                action=_use_card("杀", targets=(P3,)),
            ),
            OptionView(
                "with_grant",
                "实际公开拥有技能",
                action=_use_card("杀", targets=(P2,)),
            ),
        ),
    )

    before = build_production_observation(runtime, P1)
    assert next(v for v in before.players if v.id == P2).skills == ()
    assert (
        engine.assess(
            CognitionContext(before, request.context),
            PlayerAssessmentQuery(P2, "growth"),
        ).score
        is None
    )
    before_policy = CognitiveStructuredPolicy(bundle)
    assert run_policy(before_policy, before, request, choice) == pick("no_skill")
    assert before_policy.telemetry.decisions[-1].cognition_evidence == ()

    drive(runtime, runtime.grant_skill_effect(P2, SHENG_LUN))
    after_grant = build_production_observation(runtime, P1)
    assert next(v for v in after_grant.players if v.id == P2).skills == (str(SHENG_LUN),)
    granted = engine.assess(
        CognitionContext(after_grant, request.context),
        PlayerAssessmentQuery(P2, "growth"),
    )
    assert granted.score == 6.0 and granted.covered
    granted_policy = CognitiveStructuredPolicy(bundle)
    assert run_policy(granted_policy, after_grant, request, choice) == pick("with_grant")
    granted_evidence = granted_policy.telemetry.decisions[-1].cognition_evidence
    assert any(
        item.query_kind == "PlayerAssessmentQuery"
        and item.source == "diy.user_design.guo_jia.sheng_lun.cognition@1"
        and item.skill_id == str(SHENG_LUN)
        and item.score == 6.0
        and "胜论可见" in item.reason
        for item in granted_evidence
    )

    instance = state.players[P2].skills[0].instance
    drive(runtime, runtime.revoke_skill_effect(P2, instance, reason="test revoke"))
    revoked = build_production_observation(runtime, P1)
    assert next(v for v in revoked.players if v.id == P2).skills == ()
    assert (
        engine.assess(
            CognitionContext(revoked, request.context),
            PlayerAssessmentQuery(P2, "growth"),
        ).score
        is None
    )
    revoked_policy = CognitiveStructuredPolicy(bundle)
    assert run_policy(revoked_policy, revoked, request, choice) == pick("no_skill")
    assert revoked_policy.telemetry.decisions[-1].cognition_evidence == ()


def test_guo_jia_cognition_marks_self_lethal_yi_ji_at_one_max_health() -> None:
    bundle = StrategyLoader().load_paths([GUO_STRATEGY_SOURCE])
    engine = bundle.cognition_engine()
    base = _observation(p1_skills=(str(SHENG_LUN), str(YI_JI)))
    low_max_players = tuple(
        replace(player, health=1, max_health=1) if player.id == P1 else player
        for player in base.players
    )
    low_max = replace(base, players=low_max_players)
    action = UseActiveActionView(
        player=int(P1),
        skill=str(YI_JI),
        instance=1,
        offer_key="bestow",
    )
    query = ActionValueQuery(P1, action)

    low = engine.assess(CognitionContext(low_max, _request().context), query)
    assert low.covered and low.score == -120.0
    assert [item.source for item in low.estimates] == ["diy.user_design.guo_jia.yi_ji.cognition@1"]
    assert low.estimates[0].skill_id == str(YI_JI)

    healthy = engine.assess(CognitionContext(base, _request().context), query)
    assert not healthy.covered

    without_skill = _observation()
    hidden = engine.assess(CognitionContext(without_skill, _request().context), query)
    assert not hidden.covered


def test_observation_equivalent_hidden_states_produce_identical_cognitive_decisions() -> None:
    rules = RuleBook(ExtensionLoader().load_paths([CAO_SOURCE]))
    first_runtime, _rules, _recorder, _ids = _runtime(
        {1: (), 2: ("闪", "杀"), 3: ()},
        seats=(1, 2, 3),
        policies={P1: ScriptedPolicy(lambda *_args: pick("unused"))},
        triggers=rules,
    )
    second_runtime, _rules, _recorder, _ids = _runtime(
        {1: (), 2: ("杀", "闪"), 3: ()},
        seats=(1, 2, 3),
        policies={P1: ScriptedPolicy(lambda *_args: pick("unused"))},
        triggers=rules,
    )
    first_runtime.state.players[P2].role = "loyalist"
    second_runtime.state.players[P2].role = "rebel"
    first_obs = build_production_observation(first_runtime, P1)
    second_obs = build_production_observation(second_runtime, P1)
    assert first_obs == second_obs
    assert next(v for v in first_obs.players if v.id == P2).hand is None
    assert next(v for v in first_obs.players if v.id == P2).own_role is None

    bundle = StrategyLoader().load_paths([CAO_STRATEGY_SOURCE])
    choice = ChoiceView(
        "options",
        "选择目标",
        options=(
            OptionView("p2", "目标二", action=_use_card("杀", targets=(P2,))),
            OptionView("p3", "目标三", action=_use_card("杀", targets=(P3,))),
        ),
    )
    first_policy = CognitiveStructuredPolicy(bundle)
    second_policy = CognitiveStructuredPolicy(bundle)
    first_selection = run_policy(first_policy, first_obs, _request(), choice)
    second_selection = run_policy(second_policy, second_obs, _request(), choice)
    assert first_selection == second_selection
    assert first_policy.telemetry == second_policy.telemetry


def test_guo_jia_production_transfer_activates_stranger_cognition_for_other_generals() -> None:
    content = ExtensionLoader().load_paths([GUO_SOURCE, DONG_SOURCE])
    bundle = StrategyLoader().load_paths([GUO_STRATEGY_SOURCE])
    created: dict[PlayerId, CognitiveStructuredPolicy] = {}

    def factory(game_id: str, player: PlayerId, seed: int) -> CognitiveStructuredPolicy:
        del game_id
        policy = CognitiveStructuredPolicy(bundle)
        created[player] = policy
        return policy

    run = run_development_game(
        DevelopmentConfig(
            # One authored 郭嘉 starts with 胜论; a later seat in this fixed
            # development scenario receives it from 遗计 and then acts. Its
            # public cognition marks self-lethal use at 1 max health.
            seed=9,
            game_id="guo-cognition-transfer-production",
            max_phases=384,
            max_actions=1000,
            policy="structured",
            generals=("郭嘉",) + ("董卓",) * 7,
        ),
        factory,
        content=content,
    )

    assert run.status == "development-terminal"
    assert all(record.accepted for record in run.trace.decisions)
    source = "diy.user_design.guo_jia.sheng_lun.cognition@1"
    recipients_with_evidence = {
        player: [
            evidence
            for rationale in policy.telemetry.decisions
            for evidence in rationale.cognition_evidence
            if evidence.source == source
        ]
        for player, policy in created.items()
    }
    assert recipients_with_evidence[P1]
    final_state = run.trace.final_state
    assert isinstance(final_state, dict)
    final_players = final_state["players"]
    assert isinstance(final_players, dict)
    transferred_holders = {
        PlayerId(int(seat))
        for seat, player in final_players.items()
        if seat != "1" and any(grant[1] == str(SHENG_LUN) for grant in player.get("skills", []))
    }
    assert transferred_holders, "the fixed development scenario granted 胜论 to another seat"
    assert any(recipients_with_evidence[player] for player in transferred_holders), (
        "a transferred holder acted with visible-胜论 cognition evidence"
    )
    assert sum(bool(items) for items in recipients_with_evidence.values()) >= 2
    for evidence in (item for items in recipients_with_evidence.values() for item in items):
        assert evidence.skill_id == str(SHENG_LUN)
        assert evidence.query_kind == "PlayerAssessmentQuery"
        assert "胜论可见" in evidence.reason


def test_same_general_can_swap_policies_and_cognition_never_changes_rule_legality() -> None:
    content = ExtensionLoader().load_paths([CAO_SOURCE])
    bundle = StrategyLoader().load_paths([CAO_STRATEGY_SOURCE])
    ablated = StrategyBundle(
        packages=bundle.packages,
        contributions=(),
        recommendations=bundle.recommendations,
    )
    config = DevelopmentConfig(
        seed=3,
        game_id="strategy-policy-swap",
        max_phases=24,
        max_actions=120,
        policy="structured",
        generals=("曹操",) * 8,
    )
    general_ids = {PlayerId(seat): "diy.user_design.cao_cao" for seat in range(1, 9)}
    recommended_factory = seat_policy_factory(
        bundle,
        general_ids_by_seat=general_ids,
        fallback=structured_policy_factory,
    )
    recommended = run_development_game(config, recommended_factory, content=content)
    generic_active = run_development_game(
        replace(config, game_id="strategy-policy-swap-generic"),
        lambda _game_id, _player, _seed: CognitiveStructuredPolicy(bundle),
        content=content,
    )
    generic_ablated = run_development_game(
        replace(config, game_id="strategy-policy-swap-ablated"),
        lambda _game_id, _player, _seed: CognitiveStructuredPolicy(ablated),
        content=content,
    )
    structured = run_development_game(
        replace(config, game_id="strategy-policy-swap-structured"),
        structured_policy_factory,
        content=content,
    )
    uniform = run_development_game(
        replace(config, game_id="strategy-policy-swap-uniform", policy="uniform"),
        uniform_policy_factory,
        content=content,
    )
    runs = (recommended, generic_active, generic_ablated, structured, uniform)
    assert all(run.status in {"capped", "development-terminal"} for run in runs)
    assert all(all(record.accepted for record in run.trace.decisions) for run in runs)
    assert all(run.trace.rules_version == recommended.trace.rules_version for run in runs)
    policy_versions = {tuple(sorted(set(run.trace.policies.values()))) for run in runs}
    assert len(policy_versions) == 5
    assert all(
        version.startswith("diy.user-design.cao-cao.recommended@6+8+10@")
        for version in recommended.trace.policies.values()
    )
    assert all(
        f"+bundle:{bundle.fingerprint[:12]}" in version
        for version in recommended.trace.policies.values()
    )
    assert all(
        version.startswith("cognitive-structured@10@")
        for version in generic_active.trace.policies.values()
    )
    assert all(
        version.startswith("cognitive-structured@10@")
        for version in generic_ablated.trace.policies.values()
    )
    assert generic_active.trace.policies != generic_ablated.trace.policies
    assert "strategy" not in recommended.trace.rules_version


def test_recommended_cao_policy_composes_identity_beliefs_and_authored_cognition() -> None:
    content = ExtensionLoader().load_paths([CAO_SOURCE])
    created: dict[PlayerId, CaoCaoRecommendedPolicy] = {}

    def factory(game_id: str, player: PlayerId, seed: int) -> CaoCaoRecommendedPolicy:
        del game_id, seed
        policy = CaoCaoRecommendedPolicy()
        created[player] = policy
        return policy

    run = run_development_game(
        DevelopmentConfig(
            seed=3,
            game_id="strategy-recommended-identity-composition",
            max_phases=24,
            max_actions=120,
            roles=ROSTER,
            policy="structured",
            generals=("曹操",) * 8,
        ),
        factory,
        content=content,
    )

    assert run.status in {"capped", "development-terminal"}
    assert all(record.accepted for record in run.trace.decisions)
    rationales = [
        rationale for policy in created.values() for rationale in policy.telemetry.decisions
    ]
    assert any("identity-belief@1" in item.sources for item in rationales)
    assert any("identity-relations@1" in item.sources for item in rationales)
    assert any("diy.user_design.cao_cao.mou_ci.cognition@3" in item.sources for item in rationales)


def test_strategy_registry_rejects_duplicates_and_missing_entrypoint(tmp_path: Path) -> None:
    duplicate = CognitionContribution(
        "duplicate",
        "1",
        MOU_CI,
        lambda _context, _query: CognitionEstimate(1.0),
    )
    registry = StrategyRegistry()
    registry.install(
        StrategyPackage("a", "1", cognition=(duplicate,)),
        digest="a" * 64,
    )
    registry.install(
        StrategyPackage("b", "1", cognition=(duplicate,)),
        digest="b" * 64,
    )
    with pytest.raises(StrategyContentError, match="duplicate cognition"):
        registry.resolve()
    bad = tmp_path / "bad_strategy.py"
    bad.write_text("SGS_EXTENSION = None\n", encoding="utf-8")
    with pytest.raises(StrategyLoadError, match="SGS_STRATEGY"):
        StrategyLoader().load_source(bad)


def test_recommended_policy_metadata_must_match_factory_result() -> None:
    wrong_id = RecommendedPolicy(
        general_id="test.general",
        policy_id="expected-policy",
        version="1",
        factory=lambda: uniform_policy_factory("test-game", P1, 1),
    )
    with pytest.raises(StrategyContentError, match="policy_id"):
        wrong_id.create()

    wrong_version = RecommendedPolicy(
        general_id="test.general",
        policy_id="uniform",
        version="2",
        factory=lambda: uniform_policy_factory("test-game", P1, 1),
    )
    with pytest.raises(StrategyContentError, match="does not match factory version"):
        wrong_version.create()
