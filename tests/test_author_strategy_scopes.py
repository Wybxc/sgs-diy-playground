"""Skill-portable and general-scoped authored strategy cognition."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from experiments.original_designs.cao_cao import MOU_CI
from experiments.original_designs.dong_zhuo import (
    BAO_XI,
    BENG_HUAI,
    JIAN_JI,
    RU_JING,
    DongZhuo,
)
from experiments.original_designs.dong_zhuo_strategy import DONG_ZHUO_CROSS_SKILL_COGNITION
from sgs.contracts.action import ActionView
from sgs.contracts.choice import ChoiceView, OptionView, Selection, pick
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.observation import (
    DecisionContext,
    DecisionRequest,
    Observation,
    PlayerView,
    PublicEvent,
)
from sgs.engine.state import SkillGrant
from sgs.rules.sdk.loader import ExtensionLoader
from sgs.rules.standard_military.observation import build_production_observation
from sgs.simulation.production import (
    DevelopmentConfig,
    run_development_game,
)
from sgs.strategy.cognition import (
    BehaviorEvidenceEstimate,
    BehaviorSignalQuery,
    CognitionContext,
    CognitionContribution,
    CognitionEngine,
    CognitionEstimate,
    CognitionQuery,
    PlayerAssessmentQuery,
    TargetResponseQuery,
)
from sgs.strategy.content import StrategyBundle, StrategyLoader
from sgs.strategy.policies import CognitiveStructuredPolicy
from sgs.strategy.sdk.policy import run_policy
from sgs.strategy.valuation import DEFAULT_PUBLIC_RESOURCE_MODEL
from tests.helpers import ScriptedPolicy, drive
from tests.test_standard_military_basic_rules import _runtime
from tests.test_trace_report import ROSTER

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
ROOT = Path(__file__).resolve().parents[1]
CAO_SOURCE = ROOT / "experiments" / "original_designs" / "cao_cao.py"
CAO_STRATEGY_SOURCE = ROOT / "experiments" / "original_designs" / "cao_cao_strategy.py"
DONG_SOURCE = ROOT / "experiments" / "original_designs" / "dong_zhuo.py"
DONG_STRATEGY_SOURCE = ROOT / "experiments" / "original_designs" / "dong_zhuo_strategy.py"


def _request(decision_id: int = 1) -> DecisionRequest:
    return DecisionRequest(
        DecisionContext(decision_id, P1, "test.author-scopes", 1, "play"),
        "options",
    )


def _observation(
    *,
    p1_general_id: str | None = None,
    p1_skills: tuple[str, ...] = (),
    p2_general_id: str | None = None,
    p2_skills: tuple[str, ...] = (),
    p2_health: int = 2,
    p2_max_health: int = 4,
    p2_name: str = "seat-2",
    p2_hand_count: int = 2,
    p3_max_health: int = 4,
    p3_hand_count: int = 2,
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
                4,
                4,
                True,
                0,
                (),
                skills=p1_skills,
                general_id=p1_general_id,
            ),
            PlayerView(
                P2,
                p2_name,
                p2_health,
                p2_max_health,
                True,
                p2_hand_count,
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
                p3_hand_count,
                None,
            ),
        ),
    )


def _slash(
    target: PlayerId,
    *,
    user: PlayerId = P1,
    source_skill: str | None = None,
    zone: str = "hand",
) -> ActionView:
    return ActionView(
        "use_card",
        (
            ("user", int(user)),
            ("name", "杀"),
            ("operation", "use"),
            (
                "materials",
                [
                    {
                        "id": 1,
                        "name": "杀" if source_skill is None else "八卦阵",
                        "suit": "club",
                        "rank": 2,
                        "zone": zone,
                    }
                ],
            ),
            ("targets", [int(target)]),
            ("selections", []),
            ("source_skill", source_skill),
            ("source_instance", 1 if source_skill is not None else None),
            ("waivers", []),
        ),
    )


def _target_choice() -> ChoiceView:
    return ChoiceView(
        "options",
        "选择杀的目标",
        options=(
            OptionView("p3", "先出现的等价目标", action=_slash(P3)),
            OptionView("p2", "后出现的公开董卓", action=_slash(P2)),
        ),
    )


def _without_general(bundle: StrategyBundle) -> StrategyBundle:
    return StrategyBundle(
        packages=bundle.packages,
        contributions=tuple(item for item in bundle.contributions if item.general_id is None),
        recommendations=bundle.recommendations,
    )


def test_general_scoped_cognition_requires_one_public_scope_and_exposes_attribution() -> None:
    with pytest.raises(ValueError, match="exactly one"):
        CognitionContribution("test.none", "1", None, lambda _context, _query: None)
    with pytest.raises(ValueError, match="exactly one"):
        CognitionContribution(
            "test.both",
            "1",
            SkillId("test.skill"),
            lambda _context, _query: None,
            general_id="test.general",
        )
    with pytest.raises(ValueError, match="non-empty general_id"):
        CognitionContribution.for_general(
            contribution_id="test.empty",
            version="1",
            general_id=" ",
            evaluate=lambda _context, _query: None,
        )
    general = CognitionContribution.for_general(
        contribution_id="test.general",
        version="2",
        general_id="test.general-id",
        evaluate=lambda _context, _query: None,
    )
    assert general.skill_id is None and general.general_id == "test.general-id"
    assert general.scope_key == "general:test.general-id"
    with pytest.raises(ValueError, match="has no skill id"):
        _ = general.skill


def test_generic_policy_uses_general_cognition_by_id_and_can_ablate_or_replace_it() -> None:
    bundle = StrategyLoader().load_paths([DONG_STRATEGY_SOURCE])
    armed = _observation(
        p2_general_id=DongZhuo.id,
        p2_skills=(str(BAO_XI), str(RU_JING)),
        p2_max_health=5,
    )
    engine = CognitionEngine(bundle.contributions)
    assessment = engine.assess(
        CognitionContext(armed, _request().context),
        PlayerAssessmentQuery(P2, "growth"),
    )
    assert assessment.covered and assessment.score == 4.0
    assert assessment.sources == ("diy.user_design.dong_zhuo.cross_skill.cognition@1",)
    [estimate] = assessment.estimates
    assert estimate.skill_id is None and estimate.general_id == DongZhuo.id
    assert "入京条件" in estimate.reason

    baseline = CognitiveStructuredPolicy(resource_model=None)
    active = CognitiveStructuredPolicy(bundle, resource_model=None)
    ablated = CognitiveStructuredPolicy(_without_general(bundle), resource_model=None)
    assert run_policy(baseline, armed, _request(1), _target_choice()) == pick("p3")
    assert run_policy(active, armed, _request(1), _target_choice()) == pick("p2")
    assert run_policy(ablated, armed, _request(2), _target_choice()) == pick("p3")
    evidence = active.telemetry.decisions[-1].cognition_evidence
    assert any(
        item.source == "diy.user_design.dong_zhuo.cross_skill.cognition@1"
        and item.skill_id is None
        and item.general_id == DongZhuo.id
        and item.query_kind == "PlayerAssessmentQuery"
        and "入京条件" in item.reason
        for item in evidence
    )
    assert ablated.version != active.version
    assert all(
        source != DONG_ZHUO_CROSS_SKILL_COGNITION.source
        for source in ablated.telemetry.decisions[-1].sources
    )
    serialized = active.telemetry.decisions[-1].to_dict()["cognition_evidence"]
    assert serialized[0]["skill_id"] is None
    assert serialized[0]["general_id"] == DongZhuo.id

    localized_decoy = _observation(
        p2_general_id="test.other.general",
        p2_skills=(str(BAO_XI), str(RU_JING)),
        p2_max_health=5,
        p2_name="董卓",
    )
    assert (
        engine.assess(
            CognitionContext(localized_decoy, _request().context),
            PlayerAssessmentQuery(P2, "growth"),
        ).covered
        is False
    )
    tied = _observation(
        p2_general_id=DongZhuo.id,
        p2_skills=(str(BAO_XI), str(RU_JING)),
        p2_max_health=5,
        p3_max_health=5,
    )
    assert (
        engine.assess(
            CognitionContext(tied, _request().context),
            PlayerAssessmentQuery(P2, "growth"),
        ).covered
        is False
    )

    replacement = CognitionContribution.for_general(
        contribution_id="test.dong-zhuo.alternative",
        version="4",
        general_id=DongZhuo.id,
        evaluate=lambda context, query: (
            CognitionEstimate(-3.0, 0.5, "alternate cross-skill heuristic")
            if isinstance(query, PlayerAssessmentQuery)
            and query.player == P2
            and query.dimension == "growth"
            and context.has_general(P2, DongZhuo.id)
            else None
        ),
    )
    replaced_bundle = StrategyBundle(
        packages=bundle.packages,
        contributions=(
            *tuple(item for item in bundle.contributions if item.general_id is None),
            replacement,
        ),
        recommendations=bundle.recommendations,
    )
    replaced = CognitiveStructuredPolicy(replaced_bundle, resource_model=None)
    assert run_policy(replaced, armed, _request(3), _target_choice()) == pick("p3")
    assert any(
        item.source == "test.dong-zhuo.alternative@4" and item.general_id == DongZhuo.id
        for item in replaced.telemetry.decisions[-1].cognition_evidence
    )
    assert replaced.version not in {active.version, ablated.version}


def test_target_response_risk_overrides_public_capacity_and_falls_back_when_uncovered() -> None:
    bundle = StrategyLoader().load_paths([CAO_STRATEGY_SOURCE])
    observation = _observation(
        p1_skills=(str(MOU_CI),),
        p2_hand_count=0,
        p3_hand_count=4,
    )
    converted_choice = ChoiceView(
        "options",
        "选择谋刺转化杀的目标",
        options=(
            OptionView(
                "public_hard",
                "公开手牌较多的目标",
                action=_slash(P3, source_skill=str(MOU_CI), zone="equipment"),
            ),
            OptionView(
                "public_easy",
                "公开手牌较少的目标",
                action=_slash(P2, source_skill=str(MOU_CI), zone="equipment"),
            ),
        ),
    )
    fallback = CognitiveStructuredPolicy(resource_model=DEFAULT_PUBLIC_RESOURCE_MODEL)
    cognitive = CognitiveStructuredPolicy(bundle)
    ablated = CognitiveStructuredPolicy(
        StrategyBundle(
            packages=bundle.packages,
            contributions=(),
            recommendations=bundle.recommendations,
        )
    )
    assert run_policy(fallback, observation, _request(1), converted_choice) == pick("public_easy")
    assert run_policy(ablated, observation, _request(2), converted_choice) == pick("public_easy")
    assert run_policy(cognitive, observation, _request(3), converted_choice) == pick("public_hard")

    rationale = cognitive.telemetry.decisions[-1]
    response_evidence = [
        item for item in rationale.cognition_evidence if item.query_kind == "TargetResponseQuery"
    ]
    assert response_evidence
    assert all(
        item.source == "diy.user_design.cao_cao.mou_ci.cognition@2"
        and item.skill_id == str(MOU_CI)
        and item.score == 0.05
        and item.confidence == 0.9
        and "预期响应风险显著降低" in item.reason
        for item in response_evidence
    )
    assert "diy.user_design.cao_cao.mou_ci.cognition@2" in rationale.sources
    assert DEFAULT_PUBLIC_RESOURCE_MODEL.source in rationale.sources

    normal_choice = ChoiceView(
        "options",
        "选择普通杀的目标",
        options=(
            OptionView("public_hard", "公开手牌较多", action=_slash(P3)),
            OptionView("public_easy", "公开手牌较少", action=_slash(P2)),
        ),
    )
    assert run_policy(cognitive, observation, _request(4), normal_choice) == pick("public_easy")
    assert not any(
        item.query_kind == "TargetResponseQuery"
        for item in cognitive.telemetry.decisions[-1].cognition_evidence
    )


def test_target_response_risk_is_bounded_and_composes_as_weighted_probability() -> None:
    first = SkillId("test.target-response.first")
    second = SkillId("test.target-response.second")
    observation = _observation(p1_skills=(str(first), str(second)))

    def contribution(skill: SkillId, score: float, confidence: float) -> CognitionContribution:
        return CognitionContribution(
            contribution_id=str(skill),
            version="1",
            skill_id=skill,
            evaluate=lambda _context, query: (
                CognitionEstimate(score, confidence)
                if isinstance(query, TargetResponseQuery)
                else None
            ),
        )

    engine = CognitionEngine(
        (
            contribution(first, 0.2, 0.2),
            contribution(second, 0.8, 0.8),
        )
    )
    assessment = engine.assess(
        CognitionContext(observation, _request().context),
        TargetResponseQuery(actor=P1, target=P2, action=_slash(P2)),
    )
    assert assessment.score == pytest.approx(0.68)
    score = assessment.score
    assert score is not None and 0.0 <= score <= 1.0
    assert assessment.sources == (
        "test.target-response.first@1",
        "test.target-response.second@1",
    )

    bad = contribution(SkillId("test.target-response.bad"), 1.2, 0.8)
    with pytest.raises(ValueError, match=r"target response risk.*within \[0, 1\]"):
        CognitionEngine((bad,)).assess(
            CognitionContext(
                _observation(p1_skills=("test.target-response.bad",)),
                _request().context,
            ),
            TargetResponseQuery(actor=P1, target=P2, action=_slash(P2)),
        )


def test_portable_skill_cognition_and_general_cognition_update_on_real_grants() -> None:
    runtime, _rules, _recorder, _ids = _runtime(
        {1: (), 2: ("闪", "闪", "闪", "闪"), 3: ("闪", "闪", "闪", "闪")},
        seats=(1, 2, 3),
        policies={P1: ScriptedPolicy(lambda *_args: pick("unused"))},
    )
    state = runtime.state
    state.players[P2].general_id = DongZhuo.id
    state.players[P2].max_health = 5
    state.players[P2].health = 5
    state.players[P2].name = "未使用本地化名字"
    state.players[P1].name = "董卓"
    bundle = StrategyLoader().load_paths([DONG_STRATEGY_SOURCE])
    engine = CognitionEngine(bundle.contributions)
    request = _request()

    before = build_production_observation(runtime, P1)
    assert next(view for view in before.players if view.id == P2).general_id == DongZhuo.id
    assert (
        engine.assess(
            CognitionContext(before, request.context),
            PlayerAssessmentQuery(P2, "growth"),
        ).covered
        is False
    )

    bao_xi_instance = drive(runtime, runtime.grant_skill_effect(P2, BAO_XI))
    drive(runtime, runtime.grant_skill_effect(P2, RU_JING))
    prepared = build_production_observation(runtime, P1)
    assert next(view for view in prepared.players if view.id == P2).skills == (
        str(BAO_XI),
        str(RU_JING),
    )
    prepared_assessment = engine.assess(
        CognitionContext(prepared, request.context),
        PlayerAssessmentQuery(P2, "growth"),
    )
    assert prepared_assessment.score == 4.0
    assert prepared_assessment.sources == (DONG_ZHUO_CROSS_SKILL_COGNITION.source,)

    drive(runtime, runtime.revoke_skill_effect(P2, bao_xi_instance, reason="test awaken"))
    drive(runtime, runtime.grant_skill_effect(P2, BENG_HUAI))
    drive(runtime, runtime.grant_skill_effect(P2, JIAN_JI))
    awakened = build_production_observation(runtime, P1)
    assert next(view for view in awakened.players if view.id == P2).skills == (
        str(RU_JING),
        str(BENG_HUAI),
        str(JIAN_JI),
    )
    awakened_policy = CognitiveStructuredPolicy(bundle, resource_model=None)
    assert run_policy(awakened_policy, awakened, request, _target_choice()) == pick("p3")
    general_evidence = [
        item
        for item in awakened_policy.telemetry.decisions[-1].cognition_evidence
        if item.source == DONG_ZHUO_CROSS_SKILL_COGNITION.source
    ]
    assert len(general_evidence) == 1
    assert general_evidence[0].score == -0.8
    assert general_evidence[0].skill_id is None
    assert general_evidence[0].general_id == DongZhuo.id
    assert "崩坏与僭极" in general_evidence[0].reason

    skill_instance = drive(runtime, runtime.grant_skill_effect(P1, JIAN_JI))
    assert isinstance(skill_instance, int) and skill_instance > 0
    # Keep health tied while making only P2 eligible for the portable skill's
    # max-health response-suppression heuristic.
    state.players[P2].max_health = 4
    state.players[P2].health = 2
    state.players[P3].max_health = 5
    state.players[P3].health = 2
    portable = build_production_observation(runtime, P1)
    assert next(view for view in portable.players if view.id == P1).general_id is None
    assert next(view for view in portable.players if view.id == P1).skills == (str(JIAN_JI),)
    assert (
        engine.assess(
            CognitionContext(portable, request.context),
            PlayerAssessmentQuery(P1, "growth"),
        ).covered
        is False
    )
    portable_policy = CognitiveStructuredPolicy(bundle)
    assert run_policy(portable_policy, portable, request, _target_choice()) == pick("p2")
    portable_evidence = portable_policy.telemetry.decisions[-1].cognition_evidence
    assert any(
        item.source == "diy.user_design.dong_zhuo.jian_ji.cognition@2"
        and item.skill_id == str(JIAN_JI)
        and item.general_id is None
        and item.query_kind == "TargetResponseQuery"
        for item in portable_evidence
    )

    drive(runtime, runtime.revoke_skill_effect(P1, skill_instance, reason="test revoke"))
    revoked = build_production_observation(runtime, P1)
    revoked_policy = CognitiveStructuredPolicy(bundle)
    run_policy(revoked_policy, revoked, request, _target_choice())
    assert not any(
        item.source == "diy.user_design.dong_zhuo.jian_ji.cognition@2"
        and item.query_kind == "TargetResponseQuery"
        for item in revoked_policy.telemetry.decisions[-1].cognition_evidence
    )


def test_general_behavior_cognition_matches_public_id_and_legal_history_only() -> None:
    seats = tuple(PlayerId(seat) for seat in range(1, 9))
    general_id = "test.author-behavior-general"
    event = PublicEvent(10, "card_committed", P2, (P1,), "")

    def observation(*, actor_general_id: str | None) -> Observation:
        return Observation(
            observer=P1,
            turn=1,
            phase="play",
            active_player=P2,
            alive=seats,
            players=tuple(
                PlayerView(
                    seat,
                    "同名武将" if seat == P2 else f"seat-{int(seat)}",
                    4,
                    4,
                    True,
                    0,
                    (),
                    own_role="lord" if seat == P1 else None,
                    general_id=(actor_general_id if seat == P2 else None),
                )
                for seat in seats
            ),
            public_events=(event,),
        )

    def evaluate(
        context: CognitionContext, query: CognitionQuery
    ) -> BehaviorEvidenceEstimate | None:
        if not isinstance(query, BehaviorSignalQuery):
            return None
        if not context.has_general(query.player, general_id):
            return None
        return BehaviorEvidenceEstimate(
            role_rates={"lord": 0.03, "loyalist": 0.2, "rebel": 0.7, "renegade": 0.4},
            peer_baseline=0.25,
            reason="general-scoped behavior heuristic",
        )

    contribution = CognitionContribution.for_general(
        contribution_id="test.general-behavior",
        version="1",
        general_id=general_id,
        evaluate=evaluate,
    )
    engine = CognitionEngine((contribution,))
    context = CognitionContext(observation(actor_general_id=general_id), _request().context)
    [evidence] = engine.behavior_evidence(context, event)
    assert evidence.source == "test.general-behavior@1"
    assert evidence.public_event_sequence == event.sequence
    assert evidence.reason == "general-scoped behavior heuristic"
    assert (
        engine.behavior_evidence(
            CognitionContext(observation(actor_general_id=None), _request().context),
            event,
        )
        == ()
    )
    with pytest.raises(ValueError, match="legal public history"):
        engine.behavior_evidence(
            context,
            PublicEvent(11, "card_committed", P2, (P1,), ""),
        )


def test_general_cognition_is_identical_for_observation_equivalent_hidden_states() -> None:
    first_runtime, _rules, _recorder, _ids = _runtime(
        {1: (), 2: ("闪", "杀"), 3: ()},
        seats=(1, 2, 3),
        policies={P1: ScriptedPolicy(lambda *_args: pick("unused"))},
    )
    second_runtime, _rules, _recorder, _ids = _runtime(
        {1: (), 2: ("杀", "闪"), 3: ()},
        seats=(1, 2, 3),
        policies={P1: ScriptedPolicy(lambda *_args: pick("unused"))},
    )
    for runtime, role in ((first_runtime, "loyalist"), (second_runtime, "rebel")):
        state = runtime.state
        state.players[P2].role = role
        state.players[P2].general_id = DongZhuo.id
        state.players[P2].name = "same-public-name"
        state.players[P2].max_health = 5
        state.players[P2].health = 5
        state.players[P2].skills.extend((SkillGrant(1, BAO_XI), SkillGrant(2, RU_JING)))
    first = build_production_observation(first_runtime, P1)
    second = build_production_observation(second_runtime, P1)
    assert first == second
    assert next(view for view in first.players if view.id == P2).hand is None
    bundle = StrategyLoader().load_paths([DONG_STRATEGY_SOURCE])
    first_policy = CognitiveStructuredPolicy(bundle, resource_model=None)
    second_policy = CognitiveStructuredPolicy(bundle, resource_model=None)
    assert run_policy(first_policy, first, _request(1), _target_choice()) == run_policy(
        second_policy, second, _request(1), _target_choice()
    )
    assert first_policy.telemetry == second_policy.telemetry


def test_production_observation_exposes_general_ids_and_general_cognition_is_legal() -> None:
    content = ExtensionLoader().load_paths([CAO_SOURCE, DONG_SOURCE])
    bundle = StrategyLoader().load_paths([CAO_STRATEGY_SOURCE, DONG_STRATEGY_SOURCE])
    generals = ("董卓", "曹操", "曹操", "曹操", "曹操", "曹操", "曹操", "曹操")
    captured: dict[PlayerId, Observation] = {}

    def capture(_game_id: str, player: PlayerId, _seed: int) -> Any:
        delegate = CognitiveStructuredPolicy(bundle)

        class CapturingPolicy:
            policy_id = delegate.policy_id
            version = delegate.version

            async def decide(
                self,
                observation: Observation,
                request: DecisionRequest,
                choice: ChoiceView,
            ) -> Selection:
                captured.setdefault(player, observation)
                return await delegate.decide(observation, request, choice)

            @property
            def telemetry(self) -> Any:
                return delegate.telemetry

        return CapturingPolicy()

    config = DevelopmentConfig(
        seed=3,
        game_id="general-cognition-production",
        max_phases=24,
        max_actions=120,
        roles=ROSTER,
        policy="structured",
        generals=generals,
    )
    run = run_development_game(config, capture, content=content)
    assert run.status in {"capped", "development-terminal"}
    assert all(record.accepted for record in run.trace.decisions)
    assert captured
    observer = captured[P1]
    seat_one = next(view for view in observer.players if view.id == P1)
    seat_two = next(view for view in observer.players if view.id == P2)
    assert seat_one.general_id == content.general("董卓").id
    assert seat_two.general_id == content.general("曹操").id
    assert seat_one.general_id != seat_one.name
    assert seat_two.hand is None
    assessment = CognitionEngine(bundle.contributions).assess(
        CognitionContext(observer, _request().context),
        PlayerAssessmentQuery(P1, "growth"),
    )
    assert assessment.covered
    assert assessment.sources == (DONG_ZHUO_CROSS_SKILL_COGNITION.source,)

    ablated_run = run_development_game(
        config,
        lambda _game_id, _player, _seed: CognitiveStructuredPolicy(_without_general(bundle)),
        content=content,
    )
    assert ablated_run.status in {"capped", "development-terminal"}
    assert all(record.accepted for record in ablated_run.trace.decisions)
    assert ablated_run.trace.rules_version == run.trace.rules_version
    assert ablated_run.trace.policies != run.trace.policies
