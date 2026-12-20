"""Recommended algorithms share one complete, observable public cognition environment."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from experiments.original_designs.cao_cao import MOU_CI, CaoCao
from experiments.original_designs.cao_cao_strategy import (
    MOU_CI_COGNITION,
    CaoCaoRecommendedPolicy,
)
from experiments.original_designs.dong_zhuo import (
    BAO_XI,
    JIAN_JI,
    RU_JING,
    DongZhuo,
)
from experiments.original_designs.dong_zhuo_strategy import (
    DONG_ZHUO_CROSS_SKILL_COGNITION,
    JIAN_JI_COGNITION,
    DongZhuoRecommendedPolicy,
)
from experiments.original_designs.guo_jia import SHENG_LUN
from sgs.contracts.action import ActionView
from sgs.contracts.choice import ChoiceView, OptionView, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionContext, DecisionRequest, Observation, PlayerView
from sgs.engine.state import SkillGrant
from sgs.rules.sdk.loader import ExtensionLoader
from sgs.rules.standard_military.observation import build_production_observation
from sgs.simulation.production import (
    DevelopmentConfig,
    run_development_game,
    structured_policy_factory,
)
from sgs.strategy.cognition import CognitionEngine
from sgs.strategy.content import (
    RecommendedPolicy,
    StrategyContentError,
    StrategyLoader,
    seat_policy_factory,
)
from sgs.strategy.policies import BeliefStructuredPolicy, CognitiveStructuredPolicy
from sgs.strategy.sdk.policy import run_policy
from tests.helpers import ScriptedPolicy, drive
from tests.test_standard_military_basic_rules import _runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
ROOT = Path(__file__).resolve().parents[1]
CAO_SOURCE = ROOT / "experiments" / "original_designs" / "cao_cao.py"
CAO_STRATEGY_SOURCE = ROOT / "experiments" / "original_designs" / "cao_cao_strategy.py"
DONG_SOURCE = ROOT / "experiments" / "original_designs" / "dong_zhuo.py"
DONG_STRATEGY_SOURCE = ROOT / "experiments" / "original_designs" / "dong_zhuo_strategy.py"
GUO_STRATEGY_SOURCE = ROOT / "experiments" / "original_designs" / "guo_jia_strategy.py"


def _request(decision_id: int = 1) -> DecisionRequest:
    return DecisionRequest(
        DecisionContext(decision_id, P1, "test.recommended-cognition", 1, "play"),
        "options",
    )


def _observation(
    *,
    p1_general_id: str | None = None,
    p1_skills: tuple[str, ...] = (),
    p2_general_id: str | None = None,
    p2_skills: tuple[str, ...] = (),
    p2_max_health: int = 4,
    p3_max_health: int = 4,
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
                "seat-1",
                2,
                4,
                True,
                0,
                (),
                skills=p1_skills,
                general_id=p1_general_id,
            ),
            PlayerView(
                P2,
                "seat-2",
                2,
                p2_max_health,
                True,
                1,
                None,
                skills=p2_skills,
                general_id=p2_general_id,
            ),
            PlayerView(
                P3,
                "seat-3",
                2,
                p3_max_health,
                True,
                1,
                None,
            ),
        ),
    )


def _slash(target: PlayerId) -> ActionView:
    return ActionView(
        "use_card",
        (
            ("user", int(P1)),
            ("name", "杀"),
            ("operation", "use"),
            (
                "materials",
                [
                    {
                        "id": 1,
                        "name": "杀",
                        "suit": "club",
                        "rank": 2,
                        "zone": "hand",
                    }
                ],
            ),
            ("targets", [int(target)]),
            ("selections", []),
            ("source_skill", None),
            ("source_instance", None),
            ("waivers", []),
        ),
    )


def _target_choice() -> ChoiceView:
    return ChoiceView(
        "options",
        "选择攻击目标",
        options=(
            OptionView("p3", "普通目标", action=_slash(P3)),
            OptionView("p2", "公开认知目标", action=_slash(P2)),
        ),
    )


def _cognition_sources(policy: Any) -> set[str]:
    return {
        source
        for rationale in policy.telemetry.decisions
        for source in rationale.sources
        if source.startswith("diy.user_design.")
    }


def test_mixed_recommended_policies_share_one_complete_public_environment() -> None:
    content = ExtensionLoader().load_paths([CAO_SOURCE, DONG_SOURCE])
    bundle = StrategyLoader().load_paths([CAO_STRATEGY_SOURCE, DONG_STRATEGY_SOURCE])
    # Make Dong Zhuo the lord so the corrected production initialization
    # uniquely awakens him and publicly grants 僭极 before strategy decisions.
    generals = ("董卓", "曹操", "曹操", "曹操", "董卓", "董卓", "董卓", "曹操")
    general_ids = {
        PlayerId(seat): content.general(name).id for seat, name in enumerate(generals, start=1)
    }
    factory = seat_policy_factory(
        bundle,
        general_ids_by_seat=general_ids,
        fallback=structured_policy_factory,
    )
    created: dict[PlayerId, Any] = {}

    def capturing(game_id: str, player: PlayerId, seed: int) -> Any:
        policy = factory(game_id, player, seed)
        created[player] = policy
        return policy

    run = run_development_game(
        DevelopmentConfig(
            seed=1,
            game_id="recommended-shared-mixed-cognition",
            max_phases=384,
            max_actions=1000,
            policy="structured",
            generals=generals,
        ),
        capturing,
        content=content,
    )

    assert run.status == "development-terminal"
    assert all(record.accepted for record in run.trace.decisions)
    assert created[P1].policy_id == DongZhuoRecommendedPolicy.policy_id
    assert created[P2].policy_id == CaoCaoRecommendedPolicy.policy_id
    shared = bundle.cognition_engine()
    assert len({id(policy.cognition_engine) for policy in created.values()}) == 1
    assert all(policy.contributions == shared.contributions for policy in created.values())
    assert all(
        policy.cognition_engine.fingerprint == shared.fingerprint for policy in created.values()
    )
    assert {
        MOU_CI_COGNITION.source,
    } <= _cognition_sources(created[P1])
    assert {
        JIAN_JI_COGNITION.source,
        DONG_ZHUO_CROSS_SKILL_COGNITION.source,
    } <= _cognition_sources(created[P2])
    assert all(
        version.endswith(f"+bundle:{bundle.fingerprint[:12]}")
        for version in run.trace.policies.values()
    )


def test_recommended_policy_cannot_silently_narrow_shared_cognition() -> None:
    bundle = StrategyLoader().load_paths([CAO_STRATEGY_SOURCE, DONG_STRATEGY_SOURCE])

    def narrower(
        resolved: Any,
        cognition: CognitionEngine,
    ) -> CaoCaoRecommendedPolicy:
        del resolved, cognition
        return CaoCaoRecommendedPolicy(contributions=(MOU_CI_COGNITION,))

    clipping = RecommendedPolicy(
        general_id=CaoCao.id,
        policy_id=CaoCaoRecommendedPolicy.policy_id,
        version="5",
        factory=CaoCaoRecommendedPolicy,
        bundle_factory=narrower,
    )
    with pytest.raises(StrategyContentError, match="narrowed the resolved cognition"):
        clipping.create(bundle)

    recommendation = bundle.recommended_policy(CaoCao.id)
    assert recommendation is not None
    with pytest.raises(StrategyContentError, match="does not match the resolved strategy bundle"):
        recommendation.create(bundle, cognition=CognitionEngine((MOU_CI_COGNITION,)))


def test_explicit_bundle_ablation_preserves_algorithm_and_removes_only_named_knowledge() -> None:
    bundle = StrategyLoader().load_paths([CAO_STRATEGY_SOURCE, DONG_STRATEGY_SOURCE])
    ablated = bundle.without_cognition(
        JIAN_JI_COGNITION.contribution_id,
        DONG_ZHUO_CROSS_SKILL_COGNITION.contribution_id,
    )
    assert ablated.packages == bundle.packages
    assert ablated.recommendations == bundle.recommendations
    assert {item.source for item in bundle.contributions} - {
        item.source for item in ablated.contributions
    } == {
        JIAN_JI_COGNITION.source,
        DONG_ZHUO_CROSS_SKILL_COGNITION.source,
    }
    assert ablated.fingerprint != bundle.fingerprint
    assert MOU_CI_COGNITION.source in {item.source for item in ablated.contributions}
    with pytest.raises(ValueError, match="unknown cognition contribution"):
        bundle.without_cognition("diy.unknown")

    observation = _observation(
        p1_general_id=CaoCao.id,
        p1_skills=(str(MOU_CI),),
        p2_general_id=DongZhuo.id,
        p2_skills=(str(BAO_XI), str(RU_JING)),
        p2_max_health=5,
    )
    recommendation = bundle.recommended_policy(CaoCao.id)
    assert recommendation is not None
    full_policy: Any = recommendation.create(bundle)
    ablated_policy: Any = recommendation.create(ablated)
    assert type(full_policy).__name__ == type(ablated_policy).__name__ == "CaoCaoRecommendedPolicy"
    assert full_policy.policy_id == ablated_policy.policy_id
    assert [item.source for item in full_policy.contributions] == [
        item.source for item in bundle.cognition_engine().contributions
    ]
    assert [item.source for item in ablated_policy.contributions] == [
        item.source for item in ablated.cognition_engine().contributions
    ]
    assert full_policy.version != ablated_policy.version
    assert run_policy(full_policy, observation, _request(1), _target_choice()) == pick("p2")
    assert run_policy(ablated_policy, observation, _request(2), _target_choice()) == pick("p3")
    assert not any(
        item.source in {JIAN_JI_COGNITION.source, DONG_ZHUO_CROSS_SKILL_COGNITION.source}
        for item in ablated_policy.telemetry.decisions[-1].cognition_evidence
    )


def test_generic_and_recommended_policies_update_on_public_skill_grant_and_revoke() -> None:
    runtime, _rules, _recorder, _ids = _runtime(
        {1: (), 2: (), 3: ()},
        seats=(1, 2, 3),
        policies={P1: ScriptedPolicy(lambda *_args: pick("unused"))},
    )
    state = runtime.state
    state.players[P1].general_id = CaoCao.id
    state.players[P2].general_id = "test.unlisted-general"
    bundle = StrategyLoader().load_paths(
        [CAO_STRATEGY_SOURCE, DONG_STRATEGY_SOURCE, GUO_STRATEGY_SOURCE]
    )
    shared = bundle.cognition_engine()
    generic = CognitiveStructuredPolicy(bundle, cognition=shared, resource_model=None)
    recommendation = bundle.recommended_policy(CaoCao.id)
    assert recommendation is not None
    recommended: Any = recommendation.create(bundle, cognition=shared)
    assert generic.cognition_engine is shared
    assert recommended.cognition_engine is shared
    choice = _target_choice()

    before = build_production_observation(runtime, P1)
    assert run_policy(generic, before, _request(1), choice) == pick("p3")
    assert run_policy(recommended, before, _request(1), choice) == pick("p3")

    instance = drive(runtime, runtime.grant_skill_effect(P2, SHENG_LUN))
    granted = build_production_observation(runtime, P1)
    assert next(view for view in granted.players if view.id == P2).skills == (str(SHENG_LUN),)
    assert run_policy(generic, granted, _request(2), choice) == pick("p2")
    assert run_policy(recommended, granted, _request(2), choice) == pick("p2")
    source = "diy.user_design.guo_jia.sheng_lun.cognition@1"
    assert source in _cognition_sources(generic)
    assert source in _cognition_sources(recommended)

    drive(runtime, runtime.revoke_skill_effect(P2, instance, reason="test revoke"))
    revoked = build_production_observation(runtime, P1)
    assert run_policy(generic, revoked, _request(3), choice) == pick("p3")
    assert run_policy(recommended, revoked, _request(3), choice) == pick("p3")
    assert source not in {
        item.source for item in generic.telemetry.decisions[-1].cognition_evidence
    }
    assert source not in {
        item.source for item in recommended.telemetry.decisions[-1].cognition_evidence
    }


def test_recommended_policy_is_hidden_state_invariant_and_does_not_double_count_jian_ji() -> None:
    runtimes = []
    for role, hand in (("loyalist", ("闪", "杀")), ("rebel", ("杀", "闪"))):
        runtime, _rules, _recorder, _ids = _runtime(
            {1: (), 2: hand, 3: ()},
            seats=(1, 2, 3),
            policies={P1: ScriptedPolicy(lambda *_args: pick("unused"))},
        )
        state = runtime.state
        state.players[P1].general_id = CaoCao.id
        state.players[P2].general_id = DongZhuo.id
        state.players[P2].role = role
        state.players[P2].max_health = 5
        state.players[P2].health = 5
        state.players[P2].skills.extend(
            (SkillGrant(1, BAO_XI), SkillGrant(2, RU_JING), SkillGrant(3, JIAN_JI))
        )
        runtimes.append(runtime)
    first = build_production_observation(runtimes[0], P1)
    second = build_production_observation(runtimes[1], P1)
    assert first == second
    bundle = StrategyLoader().load_paths([CAO_STRATEGY_SOURCE, DONG_STRATEGY_SOURCE])
    shared = bundle.cognition_engine()
    recommendation = bundle.recommended_policy(CaoCao.id)
    assert recommendation is not None
    first_policy: Any = recommendation.create(bundle, cognition=shared)
    second_policy: Any = recommendation.create(bundle, cognition=shared)
    assert run_policy(first_policy, first, _request(1), _target_choice()) == run_policy(
        second_policy, second, _request(1), _target_choice()
    )
    assert first_policy.telemetry == second_policy.telemetry

    dong_bundle = StrategyLoader().load_paths([DONG_STRATEGY_SOURCE])
    observation = _observation(p1_skills=(str(JIAN_JI),), p2_max_health=5, p3_max_health=3)
    generic = BeliefStructuredPolicy(dong_bundle)
    recommended = DongZhuoRecommendedPolicy(
        bundle=dong_bundle,
        cognition=dong_bundle.cognition_engine(),
    )
    generic_selection = run_policy(generic, observation, _request(1), _target_choice())
    recommended_selection = run_policy(recommended, observation, _request(1), _target_choice())
    assert recommended_selection == generic_selection
    assert recommended.telemetry.decisions[-1].score_snapshot == (
        generic.telemetry.decisions[-1].score_snapshot
    )
