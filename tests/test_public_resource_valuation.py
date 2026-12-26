"""Public resource valuation, relationship decisions, fallback and privacy."""

from __future__ import annotations

from typing import Any, cast

import pytest

from sgs.contracts.action import (
    ActionView,
    CardFaceView,
    CommitCardActionView,
    MaterialView,
    SelectCardActionView,
    UseCardActionView,
)
from sgs.contracts.choice import ChoiceView, OptionView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import (
    DecisionContext,
    DecisionRequest,
    Observation,
    PlayerView,
    VisibleCard,
)
from sgs.contracts.trace import DecisionRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.standard_military.identity import assign_identity_roles
from sgs.rules.standard_military.observation import build_production_observation
from sgs.rules.standard_military.tricks import (
    DISMANTLE,
    NULLIFY,
    TrickCardRules,
    TrickUseStatus,
)
from sgs.strategy.cognition import (
    CognitionContribution,
    CognitionEstimate,
    ResponseLikelihoodQuery,
)
from sgs.strategy.policies import BeliefStructuredPolicy, CognitiveStructuredPolicy
from sgs.strategy.relations import RelationshipAssessment
from sgs.strategy.sdk.policy import run_policy
from sgs.strategy.valuation import (
    DEFAULT_PUBLIC_RESOURCE_MODEL,
    PublicResourceModel,
)
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime
from tests.test_standard_military_identity_rules import (
    P1,
    P2,
    P3,
    P4,
    P5,
    ROSTER,
    _identity_runtime,
)

SEATS = tuple(range(1, 9))
NULLIFY_REASON = "standard_military.tricks/nullify"


def _identity_runtime_with_policies(
    hands: dict[int, tuple[str, ...]],
    policies: dict[PlayerId, Any],
) -> Any:
    return _identity_runtime(
        hands,
        policies=cast(dict[PlayerId, ScriptedPolicy], policies),
    )


def _observation(
    *,
    p1_hand: tuple[VisibleCard, ...] = (),
    p2_hand_count: int = 4,
    p3_hand_count: int = 0,
    p1_skills: tuple[str, ...] = (),
    p1_health: int = 4,
    p1_max_health: int = 4,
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
                p1_health,
                p1_max_health,
                True,
                len(p1_hand),
                p1_hand,
                skills=p1_skills,
            ),
            PlayerView(P2, "two", 4, 4, True, p2_hand_count, None),
            PlayerView(P3, "three", 4, 4, True, p3_hand_count, None),
        ),
    )


def _request(decision_id: int = 1, reason: str = "test.resource") -> DecisionRequest:
    return DecisionRequest(
        DecisionContext(decision_id, P1, reason, 1, "play"),
        "options",
    )


def _slash(target: PlayerId) -> UseCardActionView:
    return UseCardActionView(
        user=int(P1),
        name="杀",
        operation="use",
        materials=(),
        targets=(int(target),),
        selections=(),
        source_skill=None,
        source_instance=None,
        waivers=(),
    )


def _select_discard(name: str) -> SelectCardActionView:
    return SelectCardActionView(
        visibility="own",
        zone="hand",
        intent="discard",
        card=CardFaceView(name, "club", 2),
    )


def _relation(player: PlayerId, aligned: float, opposed: float) -> RelationshipAssessment:
    other = max(0.0, 1.0 - aligned - opposed)
    return RelationshipAssessment(
        player=player,
        aligned_probability=aligned,
        opposed_probability=opposed,
        other_probability=other,
        role_probabilities={"rebel": aligned, "loyalist": opposed, "renegade": other},
        most_likely_role="rebel" if aligned >= opposed else "loyalist",
    )


def test_public_resource_model_uses_only_visible_faces_or_public_hand_counts() -> None:
    model = DEFAULT_PUBLIC_RESOURCE_MODEL
    own = (
        VisibleCard(CardId(1), "闪", "diamond", 2),
        VisibleCard(CardId(2), "桃", "heart", 3),
        VisibleCard(CardId(3), "杀", "spade", 7),
    )
    observation = _observation(p1_hand=own, p2_hand_count=2, p3_hand_count=0)

    assert model.response_capacity(observation, P1) == pytest.approx(0.85)
    assert model.response_capacity(observation, P2) == pytest.approx(0.5)
    assert model.response_capacity(observation, P3) == 0.0
    assert model.response_capacity(observation, PlayerId(99)) == 0.0
    assert model.target_pressure_applies("杀")
    assert model.target_pressure_applies("过河拆桥")
    assert not model.target_pressure_applies("无中生有")
    assert model.manifest()["model_id"] == "sgs.public-resources"
    assert model.manifest()["version"] == "5"

    with pytest.raises(ValueError, match="version"):
        PublicResourceModel(version=" ")
    with pytest.raises(ValueError, match="within"):
        PublicResourceModel(rescue_hostility_threshold=1.1)
    with pytest.raises(ValueError, match="within"):
        PublicResourceModel(nullify_hostility_threshold=-0.1)
    with pytest.raises(ValueError, match="numeric"):
        PublicResourceModel(target_pressure_weight=True)
    with pytest.raises(ValueError, match="numeric"):
        PublicResourceModel(health_loss_weight=True)
    with pytest.raises(ValueError, match="within"):
        PublicResourceModel(max_health_loss_weight=500.1)


def _self_resource_actions() -> tuple[ActionView, ActionView]:
    """Use opaque labels and typed action parameters only: no skill-name lookup."""

    return (
        ActionView(
            "lose_health",
            (
                ("target", int(P1)),
                ("amount", 1),
                ("source_skill", None),
            ),
        ),
        ActionView(
            "change_max_health",
            (
                ("target", int(P1)),
                ("delta", -1),
                ("source_skill", None),
            ),
        ),
    )


def _self_resource_choice() -> ChoiceView:
    lose_health, change_max_health = _self_resource_actions()
    return ChoiceView(
        "options",
        "任意提示文字：不要根据标签解析",
        options=(
            OptionView("arbitrary-a", "任意标签甲", action=lose_health),
            OptionView("arbitrary-b", "任意标签乙", action=change_max_health),
        ),
    )


def test_public_resource_model_values_typed_self_directed_health_and_max_health_actions() -> None:
    model = DEFAULT_PUBLIC_RESOURCE_MODEL
    lose_health, change_max_health = _self_resource_actions()
    healthy = _observation()
    exposed = _observation(p1_health=1)

    assert model.self_resource_action_score(healthy, lose_health) == -50
    assert model.self_resource_action_score(healthy, change_max_health) == -60
    assert model.self_resource_action_score(exposed, lose_health) == -150
    assert model.self_resource_action_score(exposed, change_max_health) == -60

    gain = ActionView("change_max_health", (("target", int(P1)), ("delta", 1)))
    other_target = ActionView("lose_health", (("target", int(P2)), ("amount", 1)))
    malformed = ActionView("lose_health", (("target", True), ("amount", 1)))
    assert model.self_resource_action_score(exposed, gain) == 70
    assert model.self_resource_action_score(exposed, other_target) == 0
    assert model.self_resource_action_score(exposed, malformed) == 0

    tuned = PublicResourceModel(health_loss_weight=40.0)
    assert tuned.self_resource_action_score(healthy, lose_health) == -40
    assert tuned.self_resource_action_score(exposed, lose_health) == -140
    assert tuned.source != model.source


def test_resource_policy_values_voluntary_costs_contextually_without_reading_labels() -> None:
    choice = _self_resource_choice()
    baseline = CognitiveStructuredPolicy(resource_model=None)
    healthy_policy = CognitiveStructuredPolicy(resource_model=DEFAULT_PUBLIC_RESOURCE_MODEL)
    exposed_policy = CognitiveStructuredPolicy(resource_model=DEFAULT_PUBLIC_RESOURCE_MODEL)

    assert run_policy(baseline, _observation(), _request(1), choice) == pick("arbitrary-a")
    assert run_policy(healthy_policy, _observation(), _request(2), choice) == pick("arbitrary-a")
    assert run_policy(exposed_policy, _observation(p1_health=1), _request(3), choice) == pick(
        "arbitrary-b"
    )

    healthy_rationale = healthy_policy.telemetry.decisions[-1]
    assert healthy_rationale.covered
    assert healthy_rationale.fallback is None
    assert healthy_rationale.sources == (DEFAULT_PUBLIC_RESOURCE_MODEL.source,)
    assert healthy_rationale.score_snapshot is not None
    assert healthy_rationale.score_snapshot.selected_score == -20
    assert healthy_rationale.score_snapshot.runner_up_score == -30
    assert healthy_rationale.score_snapshot.score_margin == 10

    exposed_rationale = exposed_policy.telemetry.decisions[-1]
    assert exposed_rationale.covered
    assert exposed_rationale.fallback is None
    assert exposed_rationale.sources == (DEFAULT_PUBLIC_RESOURCE_MODEL.source,)
    assert exposed_rationale.score_snapshot is not None
    assert exposed_rationale.score_snapshot.selected_score == -30
    assert exposed_rationale.score_snapshot.runner_up_score == -120
    assert exposed_rationale.score_snapshot.score_margin == 90

    zero_weights = PublicResourceModel(
        version="zero-cost-test",
        health_loss_weight=0.0,
        lethal_health_loss_weight=0.0,
        exposed_health_loss_weight=0.0,
        max_health_loss_weight=0.0,
        critical_max_health_loss_weight=0.0,
        max_health_gain_weight=0.0,
    )
    zero_policy = CognitiveStructuredPolicy(resource_model=zero_weights)
    assert run_policy(zero_policy, _observation(p1_health=1), _request(4), choice) == pick(
        "arbitrary-a"
    )
    assert not zero_policy.telemetry.decisions[-1].covered
    assert zero_policy.version != exposed_policy.version


def test_resource_model_changes_attack_target_and_discard_retention_without_labels() -> None:
    observation = _observation(p2_hand_count=4, p3_hand_count=0)
    target_choice = ChoiceView(
        "options",
        "任意提示文字",
        options=(
            OptionView("p2", "不可解析标签甲", action=_slash(P2)),
            OptionView("p3", "不可解析标签乙", action=_slash(P3)),
        ),
    )
    retention_choice = ChoiceView(
        "subset",
        "选择一张弃置",
        options=(
            OptionView("nullify", "任意标签一", action=_select_discard("无懈可击")),
            OptionView("slash", "任意标签二", action=_select_discard("杀")),
        ),
        minimum=1,
        maximum=1,
    )
    without_resource = CognitiveStructuredPolicy(resource_model=None)
    with_resource = CognitiveStructuredPolicy(resource_model=DEFAULT_PUBLIC_RESOURCE_MODEL)

    assert run_policy(without_resource, observation, _request(1), target_choice) == pick("p2")
    assert run_policy(with_resource, observation, _request(1), target_choice) == pick("p3")
    assert run_policy(without_resource, observation, _request(2), retention_choice) == Selection(
        "list",
        items=(pick("nullify"),),
    )
    assert run_policy(with_resource, observation, _request(2), retention_choice) == Selection(
        "list",
        items=(pick("slash"),),
    )
    assert with_resource.telemetry.decisions[-2].sources == (DEFAULT_PUBLIC_RESOURCE_MODEL.source,)
    assert with_resource.telemetry.decisions[-1].sources == (DEFAULT_PUBLIC_RESOURCE_MODEL.source,)
    assert without_resource.version != with_resource.version
    custom = CognitiveStructuredPolicy(resource_model=PublicResourceModel(version="custom"))
    assert custom.version != with_resource.version
    assert "resource:sgs.public-resources@custom#" in custom.version
    assert custom.version.endswith("+survival:30+response_gate:0.35")


def test_policy_versions_track_effective_resource_and_response_configuration() -> None:
    base_model = PublicResourceModel()
    tuned_model = PublicResourceModel(target_pressure_weight=4.0)
    assert base_model.version == tuned_model.version == "5"
    assert base_model.manifest() != tuned_model.manifest()
    assert base_model.source != tuned_model.source
    assert base_model.source.startswith("sgs.public-resources@5#")
    assert len(base_model.source.rsplit("#", 1)[1]) == 12

    base = CognitiveStructuredPolicy(resource_model=base_model)
    tuned = CognitiveStructuredPolicy(resource_model=tuned_model)
    stricter_gate = CognitiveStructuredPolicy(
        resource_model=base_model,
        response_accept_threshold=0.6,
    )

    assert len({base.version, tuned.version, stricter_gate.version}) == 3
    assert "+resource:sgs.public-resources@5" in base.version
    assert "+response_gate:0.35" in base.version
    assert "+response_gate:0.6" in stricter_gate.version


def test_resource_relationship_decisions_return_none_when_context_is_insufficient() -> None:
    model = DEFAULT_PUBLIC_RESOURCE_MODEL
    relationships = {
        P2: _relation(P2, 0.05, 0.85),
        P3: _relation(P3, 0.85, 0.05),
        P4: _relation(P4, 0.52, 0.48),
    }

    assert model.rescue_decision(observer=P1, beneficiary=P1, relationships=relationships) is None
    assert model.rescue_decision(observer=P1, beneficiary=P5, relationships=relationships) is None
    assert model.rescue_decision(observer=P1, beneficiary=P2, relationships=relationships) is False
    assert model.rescue_decision(observer=P1, beneficiary=P3, relationships=relationships) is True
    assert model.rescue_decision(observer=P1, beneficiary=P4, relationships=relationships) is None

    assert (
        model.nullify_decision(
            observer=P1,
            beneficiary=None,
            pending_card_name="无中生有",
            relationships=relationships,
        )
        is None
    )
    assert (
        model.nullify_decision(
            observer=P1,
            beneficiary=P2,
            pending_card_name=None,
            relationships=relationships,
        )
        is None
    )
    assert (
        model.nullify_decision(
            observer=P1,
            beneficiary=P2,
            pending_card_name="杀",
            relationships=relationships,
        )
        is None
    )
    assert (
        model.nullify_decision(
            observer=P1,
            beneficiary=P2,
            pending_card_name="过河拆桥",
            relationships=relationships,
        )
        is False
    )
    assert (
        model.nullify_decision(
            observer=P1,
            beneficiary=P3,
            pending_card_name="过河拆桥",
            relationships=relationships,
        )
        is True
    )
    assert (
        model.nullify_decision(
            observer=P1,
            beneficiary=P2,
            pending_card_name="无中生有",
            relationships=relationships,
        )
        is True
    )
    assert (
        model.nullify_decision(
            observer=P1,
            beneficiary=P3,
            pending_card_name="无中生有",
            relationships=relationships,
        )
        is False
    )
    assert (
        model.nullify_decision(
            observer=P1,
            beneficiary=P1,
            pending_card_name="过河拆桥",
            relationships={},
        )
        is True
    )
    assert (
        model.nullify_decision(
            observer=P1,
            beneficiary=P1,
            pending_card_name="无中生有",
            relationships={},
        )
        is False
    )


def test_cognition_query_exposes_typed_response_source_beneficiary_and_original_card() -> None:
    skill = SkillId("test.resource-context")
    observation = _observation(p1_skills=(str(skill),))
    contribution = CognitionContribution(
        contribution_id="test.resource-context.cognition",
        version="1",
        skill_id=skill,
        evaluate=lambda _context, query: (
            CognitionEstimate(0.9, 0.8, "typed public response context")
            if isinstance(query, ResponseLikelihoodQuery)
            and query.responder == P1
            and query.source == P2
            and query.beneficiary == P1
            and query.response_to == "杀"
            and query.purpose == "evade"
            else None
        ),
    )
    choice = ChoiceView(
        "optional",
        "是否响应",
        children=(
            ChoiceView(
                "options",
                "选择响应牌",
                options=(
                    OptionView(
                        "dodge",
                        "任意标签",
                        action=CommitCardActionView(
                            player=int(P1),
                            name="闪",
                            operation="play",
                            material_count=1,
                            materials=(MaterialView(9, "闪", "diamond", 4, "hand"),),
                            virtual=False,
                            source_skill=None,
                            source_instance=None,
                            purpose="evade",
                            beneficiary=int(P1),
                            source_player=int(P2),
                            response_to="杀",
                        ),
                    ),
                ),
            ),
        ),
    )
    policy = CognitiveStructuredPolicy(
        contributions=(contribution,),
        resource_model=None,
    )

    selected = run_policy(policy, observation, _request(), choice)

    assert selected == Selection("some", items=(pick("dodge"),))
    assert policy.telemetry.decisions[-1].covered
    assert policy.telemetry.decisions[-1].sources == ("test.resource-context.cognition@1",)
    gate = policy.telemetry.decisions[-1].response_gate
    assert gate is not None
    assert (gate.mode, gate.accepted, gate.score, gate.threshold) == (
        "cognition_threshold",
        True,
        0.9,
        0.35,
    )


def test_production_rescue_uses_public_identity_relation_and_falls_back_without_model() -> None:
    ally_policy = BeliefStructuredPolicy()
    ally_runtime, ally_rules, _ally_recorder, _ally_ids = _identity_runtime_with_policies(
        {2: ("桃",)},
        policies={P2: ally_policy},
    )
    enter_play(ally_runtime, P2, 1)
    ally_runtime.change_health(P1, -4, reason="test setup")

    ally_outcome = drive(ally_runtime, ally_rules.context.resolve_damage(P4, P1, 1))

    assert ally_outcome.dying is not None and ally_outcome.dying.rescued
    assert ally_runtime.state.players[P1].alive
    assert ally_runtime.state.players[P1].health == 1
    assert ally_runtime.state.hand(P2) == ()
    assert ally_runtime.state.invariant_violations() == []
    ally_rationale = ally_policy.telemetry.decisions[-1]
    assert ally_rationale.context == "standard_military.basic/dying_rescue"
    assert ally_rationale.selected_kind == "some"
    assert ally_rationale.covered
    assert ally_rationale.sources == (
        "identity-belief@1",
        "identity-relations@1",
        DEFAULT_PUBLIC_RESOURCE_MODEL.source,
    )
    assert ally_rationale.fallback is None
    assert ally_rationale.response_gate is not None
    assert ally_rationale.response_gate.mode == "resource_preference"
    assert ally_rationale.response_gate.accepted is True
    assert ally_rationale.response_gate.sources == ally_rationale.sources

    enemy_policy = BeliefStructuredPolicy()
    enemy_runtime, enemy_rules, _enemy_recorder, _enemy_ids = _identity_runtime_with_policies(
        {2: ("桃",)},
        policies={P2: enemy_policy},
    )
    enter_play(enemy_runtime, P2, 1)
    enemy_runtime.change_health(P4, -3, reason="test setup")

    enemy_outcome = drive(enemy_runtime, enemy_rules.context.resolve_damage(P1, P4, 1))

    assert enemy_outcome.dying is not None and enemy_outcome.dying.died
    assert not enemy_runtime.state.players[P4].alive
    assert enemy_runtime.state.hand(P2) != ()
    assert enemy_runtime.state.invariant_violations() == []
    enemy_rationale = enemy_policy.telemetry.decisions[-1]
    assert enemy_rationale.selected_kind == "none"
    assert enemy_rationale.covered
    assert enemy_rationale.sources == (
        "identity-belief@1",
        "identity-relations@1",
        DEFAULT_PUBLIC_RESOURCE_MODEL.source,
    )
    assert enemy_rationale.response_gate is not None
    assert enemy_rationale.response_gate.mode == "resource_preference"
    assert enemy_rationale.response_gate.accepted is False
    assert enemy_rationale.response_gate.sources == enemy_rationale.sources

    fallback_policy = BeliefStructuredPolicy(resource_model=None)
    fallback_runtime, fallback_rules, _fallback_recorder, _fallback_ids = (
        _identity_runtime_with_policies(
            {2: ("桃",)},
            policies={P2: fallback_policy},
        )
    )
    enter_play(fallback_runtime, P2, 1)
    fallback_runtime.change_health(P4, -3, reason="test setup")

    fallback_outcome = drive(fallback_runtime, fallback_rules.context.resolve_damage(P1, P4, 1))

    assert fallback_outcome.dying is not None and fallback_outcome.dying.rescued
    assert fallback_runtime.state.players[P4].alive
    assert fallback_runtime.state.players[P4].health == 1
    fallback_rationale = fallback_policy.telemetry.decisions[-1]
    assert not fallback_rationale.covered
    assert fallback_rationale.fallback == "no_cognitive_contribution"
    assert fallback_rationale.response_gate is None


def _nullification_actions(
    recorder: MemoryRecorder, player: PlayerId
) -> list[CommitCardActionView]:
    actions: list[CommitCardActionView] = []
    for record in recorder.records:
        if (
            not isinstance(record, DecisionRecord)
            or record.player != player
            or record.context != NULLIFY_REASON
        ):
            continue
        inner = record.view.children[0]
        action = inner.options[0].action
        assert action is not None
        typed = action.typed()
        assert isinstance(typed, CommitCardActionView)
        actions.append(typed)
    return actions


def test_production_nullification_uses_beneficiary_relation_and_typed_response_context() -> None:
    refused_policy = BeliefStructuredPolicy()
    refused_runtime, _rules, refused_recorder, refused_ids = _identity_runtime_with_policies(
        {1: ("桃",), 2: (DISMANTLE,), 4: (NULLIFY,), 5: ("桃",)},
        policies={P4: refused_policy},
    )
    enter_play(refused_runtime, P2, 1)

    refused = drive(
        refused_runtime,
        TrickCardRules(refused_runtime).use_dismantle(P2, refused_ids[2][0], P1),
    )

    assert refused.status is TrickUseStatus.DISCARDED
    assert refused.nullifications == ()
    assert refused_runtime.state.hand(P4) == (refused_ids[4][0],)
    refused_rationale = refused_policy.telemetry.decisions[-1]
    assert refused_rationale.selected_kind == "none"
    assert refused_rationale.covered
    assert refused_rationale.sources == (
        "identity-belief@1",
        "identity-relations@1",
        DEFAULT_PUBLIC_RESOURCE_MODEL.source,
    )
    assert refused_rationale.response_gate is not None
    assert refused_rationale.response_gate.sources == refused_rationale.sources
    [refused_action] = _nullification_actions(refused_recorder, P4)
    assert refused_action.purpose == "nullify"
    assert refused_action.source_player == int(P2)
    assert refused_action.response_to == DISMANTLE
    assert refused_action.beneficiary == int(P1)

    accepted_policy = BeliefStructuredPolicy()
    accepted_runtime, _rules, accepted_recorder, accepted_ids = _identity_runtime_with_policies(
        {1: ("桃",), 2: (DISMANTLE,), 4: (NULLIFY,), 5: ("桃",)},
        policies={P4: accepted_policy},
    )
    enter_play(accepted_runtime, P2, 1)

    accepted = drive(
        accepted_runtime,
        TrickCardRules(accepted_runtime).use_dismantle(P2, accepted_ids[2][0], P5),
    )

    assert accepted.status is TrickUseStatus.NULLIFIED
    assert [item.user for item in accepted.nullifications] == [P4]
    assert accepted_runtime.state.hand(P5) == (accepted_ids[5][0],)
    assert accepted_runtime.state.hand(P4) == ()
    assert accepted_ids[4][0] in accepted_runtime.state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert accepted_runtime.state.invariant_violations() == []
    accepted_rationale = accepted_policy.telemetry.decisions[-1]
    assert accepted_rationale.selected_kind == "some"
    assert accepted_rationale.covered
    assert accepted_rationale.sources == (
        "identity-belief@1",
        "identity-relations@1",
        DEFAULT_PUBLIC_RESOURCE_MODEL.source,
    )
    assert accepted_rationale.response_gate is not None
    assert accepted_rationale.response_gate.sources == accepted_rationale.sources
    [accepted_action] = _nullification_actions(accepted_recorder, P4)
    assert accepted_action.source_player == int(P2)
    assert accepted_action.response_to == DISMANTLE
    assert accepted_action.beneficiary == int(P5)

    disabled_policy = BeliefStructuredPolicy(resource_model=None)
    disabled_runtime, _rules, _disabled_recorder, disabled_ids = _identity_runtime_with_policies(
        {1: ("桃",), 2: (DISMANTLE,), 4: (NULLIFY,), 5: ("桃",)},
        policies={P4: disabled_policy},
    )
    enter_play(disabled_runtime, P2, 1)

    disabled = drive(
        disabled_runtime,
        TrickCardRules(disabled_runtime).use_dismantle(P2, disabled_ids[2][0], P5),
    )

    assert disabled.status is TrickUseStatus.DISCARDED
    assert disabled_runtime.state.hand(P4) == (disabled_ids[4][0],)
    disabled_rationale = disabled_policy.telemetry.decisions[-1]
    assert disabled_rationale.selected_kind == "none"
    assert not disabled_rationale.covered
    assert disabled_rationale.fallback == "baseline_nullify_decline"


def test_nested_nullification_gets_its_own_typed_context_and_does_not_reuse_outer_polarity() -> (
    None
):
    counter_policy = BeliefStructuredPolicy()
    accepter_policy = BeliefStructuredPolicy()
    runtime, _rules, recorder, ids = _identity_runtime_with_policies(
        {1: ("桃",), 2: (DISMANTLE,), 3: (NULLIFY,), 4: (NULLIFY,), 5: ("桃",)},
        policies={P3: counter_policy, P4: accepter_policy},
    )
    enter_play(runtime, P2, 1)

    outcome = drive(runtime, TrickCardRules(runtime).use_dismantle(P2, ids[2][0], P5))

    assert outcome.status is TrickUseStatus.NULLIFIED
    assert [item.user for item in outcome.nullifications] == [P4]
    assert runtime.state.hand(P3) == (ids[3][0],)
    assert runtime.state.invariant_violations() == []
    assert [item.selected_kind for item in counter_policy.telemetry.decisions] == ["none", "none"]
    outer, nested = counter_policy.telemetry.decisions
    assert outer.covered and outer.fallback is None
    assert not nested.covered and nested.fallback == "baseline_nullify_decline"
    actions = _nullification_actions(recorder, P3)
    assert len(actions) == 2
    assert (
        actions[0].source_player,
        actions[0].response_to,
        actions[0].beneficiary,
    ) == (int(P2), DISMANTLE, int(P5))
    assert (
        actions[1].source_player,
        actions[1].response_to,
        actions[1].beneficiary,
    ) == (int(P4), NULLIFY, None)
    assert accepter_policy.telemetry.decisions[-1].covered


def test_hidden_roles_and_hand_faces_do_not_change_belief_resource_policy_output() -> None:
    swapped = dict(ROSTER)
    swapped[P2], swapped[P5] = swapped[P5], swapped[P2]
    first_runtime, _first_rules, _first_recorder, _first_ids = _runtime(
        {1: ("杀",), 2: ("桃",), 3: ("闪",), 5: ("杀",)},
        seats=SEATS,
    )
    second_runtime, _second_rules, _second_recorder, _second_ids = _runtime(
        {1: ("杀",), 2: ("闪",), 3: ("桃",), 5: ("闪",)},
        seats=SEATS,
    )
    assign_identity_roles(first_runtime.state, ROSTER)
    assign_identity_roles(second_runtime.state, swapped)
    first_observation = build_production_observation(first_runtime, P4)
    second_observation = build_production_observation(second_runtime, P4)

    assert first_observation == second_observation
    assert next(item for item in first_observation.players if item.id == P2).hand is None
    assert next(item for item in first_observation.players if item.id == P2).own_role is None
    choice = ChoiceView(
        "options",
        "选择目标",
        options=(
            OptionView("p2", "甲", action=_slash(P2)),
            OptionView("p3", "乙", action=_slash(P3)),
        ),
    )
    first_policy = BeliefStructuredPolicy()
    second_policy = BeliefStructuredPolicy()
    request = DecisionRequest(
        DecisionContext(1, P4, "test.hidden-state", 1, "play"),
        "options",
    )

    assert run_policy(first_policy, first_observation, request, choice) == run_policy(
        second_policy,
        second_observation,
        request,
        choice,
    )
    assert first_policy.telemetry.to_dict() == second_policy.telemetry.to_dict()
    assert first_policy.current_relationships[P5].to_dict() == (
        second_policy.current_relationships[P5].to_dict()
    )
