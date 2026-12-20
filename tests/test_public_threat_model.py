"""Public threat, survival exposure and relation-aware action heuristics."""

from __future__ import annotations

from typing import Any, cast

import pytest

from sgs.contracts.action import (
    CardFaceView,
    SelectCardActionView,
    UseCardActionView,
)
from sgs.contracts.choice import ChoiceView, OptionView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import (
    DecisionContext,
    DecisionRequest,
    Observation,
    PlayerView,
    VisibleCard,
)
from sgs.strategy.policies import BeliefStructuredPolicy
from sgs.strategy.relations import RelationshipAssessment
from sgs.strategy.sdk.policy import run_policy
from sgs.strategy.threat import (
    DEFAULT_PUBLIC_THREAT_MODEL,
    PublicThreatModel,
    identity_target_relation_score,
    target_relation_direction,
)

SEATS = tuple(PlayerId(seat) for seat in range(1, 9))
P1, P2, P3, P4, P5, P6, P7, P8 = SEATS


def _observation(
    *,
    observer: PlayerId = P1,
    own_role: str | None = "lord",
    revealed: dict[PlayerId, str] | None = None,
    healths: dict[PlayerId, int] | None = None,
    hand_counts: dict[PlayerId, int] | None = None,
    equip_counts: dict[PlayerId, int] | None = None,
    own_hand: tuple[VisibleCard, ...] = (),
    dead: frozenset[PlayerId] = frozenset(),
) -> Observation:
    revealed = {} if revealed is None else revealed
    healths = {} if healths is None else healths
    hand_counts = {} if hand_counts is None else hand_counts
    equip_counts = {} if equip_counts is None else equip_counts
    players: list[PlayerView] = []
    for seat in SEATS:
        own = seat == observer
        hand = own_hand if own else None
        count = len(own_hand) if own else hand_counts.get(seat, 0)
        equipment = tuple(
            VisibleCard(CardId(1000 + int(seat) * 10 + index), "八卦阵", "spade", 2)
            for index in range(equip_counts.get(seat, 0))
        )
        players.append(
            PlayerView(
                seat,
                f"seat-{int(seat)}",
                healths.get(seat, 4),
                4,
                seat not in dead,
                count,
                hand,
                equipment=equipment,
                revealed_role=revealed.get(seat),
                own_role=own_role if own else None,
            )
        )
    alive = tuple(seat for seat in SEATS if seat not in dead)
    return Observation(
        observer=observer,
        turn=1,
        phase="play",
        active_player=observer,
        alive=alive,
        players=tuple(players),
    )


def _request(*, observer: PlayerId = P1, decision_id: int = 1) -> DecisionRequest:
    return DecisionRequest(
        DecisionContext(decision_id, observer, "test.public_threat", 1, "play"),
        "options",
    )


def _relation(player: PlayerId, aligned: float, opposed: float) -> RelationshipAssessment:
    other = max(0.0, 1.0 - aligned - opposed)
    return RelationshipAssessment(
        player=player,
        aligned_probability=aligned,
        opposed_probability=opposed,
        other_probability=other,
        role_probabilities={"rebel": opposed, "loyalist": aligned, "renegade": other},
        most_likely_role="rebel" if opposed >= aligned else "loyalist",
    )


def _use_card(name: str, *, target: PlayerId, user: PlayerId = P1) -> UseCardActionView:
    return UseCardActionView(
        user=int(user),
        name=name,
        operation="use",
        materials=(),
        targets=(int(target),),
        selections=(),
        source_skill=None,
        source_instance=None,
        waivers=(),
    )


def _discard(name: str) -> SelectCardActionView:
    return SelectCardActionView(
        visibility="own",
        zone="hand",
        intent="discard",
        card=CardFaceView(name, "spade", 7),
    )


def test_threat_model_uses_public_board_facts_and_known_relations_only() -> None:
    model = DEFAULT_PUBLIC_THREAT_MODEL
    observation = _observation(
        healths={P1: 2, P2: 4, P3: 1},
        hand_counts={P2: 4, P3: 0},
        equip_counts={P2: 2},
        dead=frozenset({P4}),
    )

    assert model.source.startswith("sgs.public-threat@2#")
    assert len(model.source.rsplit("#", 1)[1]) == 12
    assert model.offensive_pressure(observation, P2) == pytest.approx(1.0)
    assert model.offensive_pressure(observation, P3) == pytest.approx(0.45 * 0.25)
    assert model.offensive_pressure(observation, P4) == 0.0
    assert model.offensive_pressure(observation, P2) > model.offensive_pressure(
        observation,
        P3,
    )
    assert model.exposure(observation, P1) == pytest.approx(0.65 * 0.5 + 0.35)
    assert model.exposure(observation, P4) == 0.0

    relationships = {
        P2: _relation(P2, 0.0, 1.0),
        P3: _relation(P3, 1.0, 0.0),
        P5: _relation(P5, 0.55, 0.45),
    }
    base_risk = model.exposure(observation, P1)
    assert model.survival_risk(observation, P1, relationships) > base_risk
    assert model.survival_risk(observation, P1) == base_risk
    assert model.survival_risk(observation, P1, {P3: relationships[P3]}) == base_risk
    assert model.survival_risk(observation, P1, {P5: relationships[P5]}) == base_risk

    hostile = identity_target_relation_score(
        observation=observation,
        actor=P1,
        targets=(int(P2),),
        card_name="杀",
        relationships=relationships,
        threat_model=model,
    )
    allied = identity_target_relation_score(
        observation=observation,
        actor=P1,
        targets=(int(P3),),
        card_name="杀",
        relationships=relationships,
        threat_model=model,
    )
    beneficial_ally = identity_target_relation_score(
        observation=observation,
        actor=P1,
        targets=(int(P3),),
        card_name="桃",
        relationships=relationships,
        threat_model=model,
    )
    assert hostile > 0.0 and allied < 0.0 and beneficial_ally > 0.0
    assert (
        identity_target_relation_score(
            observation=observation,
            actor=P1,
            targets=(int(P2),),
            card_name="自定义原创牌",
            relationships=relationships,
            threat_model=model,
        )
        == 0.0
    )
    no_threat = identity_target_relation_score(
        observation=observation,
        actor=P1,
        targets=(int(P2),),
        card_name="杀",
        relationships=relationships,
    )
    assert hostile > no_threat
    assert target_relation_direction("杀") == 1
    assert target_relation_direction("桃") == -1
    assert target_relation_direction("借刀杀人") == 0
    assert target_relation_direction("铁索连环") == 0

    own = _observation(
        healths={P1: 1},
        own_hand=(
            VisibleCard(CardId(1), "无懈可击", "spade", 11),
            VisibleCard(CardId(2), "杀", "club", 2),
        ),
        revealed={P2: "rebel"},
        hand_counts={P2: 4},
        equip_counts={P2: 2},
    )
    bonus = model.defensive_retention_bonus(
        own,
        P1,
        _discard("无懈可击"),
        {P2: relationships[P2]},
    )
    assert bonus > 0
    assert (
        model.defensive_retention_bonus(
            own,
            P1,
            SelectCardActionView(
                visibility="own",
                zone="hand",
                intent="gain",
                card=CardFaceView("无懈可击", "spade", 11),
            ),
            {P2: relationships[P2]},
        )
        == 0
    )
    assert (
        model.defensive_retention_bonus(
            own,
            P1,
            _discard("杀"),
            {P2: relationships[P2]},
        )
        == 0
    )
    assert model.manifest()["model_id"] == "sgs.public-threat"
    with pytest.raises(ValueError, match="non-empty version"):
        PublicThreatModel(version=" ")
    with pytest.raises(ValueError, match="within"):
        PublicThreatModel(threat_target_weight=6.0)
    with pytest.raises(ValueError, match="within"):
        PublicThreatModel(survival_retention_weight=101.0)


def test_survival_risk_and_retention_expose_hostile_pressure_at_zero_exposure() -> None:
    own_hand = tuple(VisibleCard(CardId(index), "杀", "club", index) for index in range(1, 5))
    healthy = _observation(
        revealed={P2: "rebel"},
        hand_counts={P2: 4},
        equip_counts={P2: 2},
        own_hand=own_hand,
    )
    model = DEFAULT_PUBLIC_THREAT_MODEL
    assert model.exposure(healthy, P1) == 0.0
    hostile = {P2: _relation(P2, 0.0, 1.0)}
    allied = {P2: _relation(P2, 1.0, 0.0)}

    risk = model.survival_risk(healthy, P1, hostile)
    assert risk == pytest.approx(0.4)
    assert 0.0 < risk <= 1.0
    assert model.survival_risk(healthy, P1, allied) == 0.0
    assert model.survival_risk(healthy, P1, {}) == 0.0
    assert model.defensive_retention_bonus(healthy, P1, _discard("闪"), hostile) == 12
    assert model.defensive_retention_bonus(healthy, P1, _discard("闪"), allied) == 0

    ablated = PublicThreatModel(pressure_floor_weight=0.0)
    assert ablated.survival_risk(healthy, P1, hostile) == 0.0
    assert ablated.manifest()["pressure_floor_weight"] == 0.0
    assert ablated.source != model.source
    assert model.manifest()["pressure_floor_weight"] == 0.8
    for invalid in (-0.1, 1.1, True, "0.5"):
        with pytest.raises(ValueError, match="pressure_floor_weight"):
            PublicThreatModel(pressure_floor_weight=cast(Any, invalid))


def test_belief_policy_scales_known_opponent_priority_by_public_pressure_and_can_ablate() -> None:
    observation = _observation(
        revealed={P2: "rebel", P3: "rebel"},
        hand_counts={P2: 4, P3: 4},
        equip_counts={P2: 2},
    )
    choice = ChoiceView(
        "options",
        "选择目标",
        options=(
            OptionView("low", "公开装备较少", action=_use_card("杀", target=P3)),
            OptionView("high", "公开装备较多", action=_use_card("杀", target=P2)),
        ),
    )
    without_threat = BeliefStructuredPolicy(
        resource_model=None,
        behavior_models=(),
        threat_model=None,
    )
    with_threat = BeliefStructuredPolicy(
        resource_model=None,
        behavior_models=(),
        threat_model=DEFAULT_PUBLIC_THREAT_MODEL,
    )

    assert run_policy(without_threat, observation, _request(), choice) == pick("low")
    assert run_policy(with_threat, observation, _request(), choice) == pick("high")
    assert without_threat.telemetry.decisions[-1].sources == (
        "identity-belief@1",
        "identity-relations@1",
    )
    assert DEFAULT_PUBLIC_THREAT_MODEL.source in with_threat.telemetry.decisions[-1].sources
    assert "+threat:sgs.public-threat@2#" in with_threat.version
    assert "+threat:none+" in without_threat.version
    assert with_threat.version != without_threat.version


def test_belief_policy_prefers_beneficial_targets_on_aligned_side() -> None:
    observation = _observation(
        revealed={P2: "rebel", P3: "loyalist"},
    )
    choice = ChoiceView(
        "options",
        "选择目标",
        options=(
            OptionView("enemy", "先出现的敌方目标", action=_use_card("桃", target=P2)),
            OptionView("ally", "后出现的友方目标", action=_use_card("桃", target=P3)),
        ),
    )
    policy = BeliefStructuredPolicy(
        resource_model=None,
        behavior_models=(),
        threat_model=None,
    )

    selected = run_policy(policy, observation, _request(), choice)

    assert selected == pick("ally")
    assert policy.telemetry.decisions[-1].covered
    assert "identity-relations@1" in policy.telemetry.decisions[-1].sources


def test_belief_policy_retains_defensive_cards_under_public_survival_risk() -> None:
    observation = _observation(
        healths={P1: 1},
        revealed={
            P2: "rebel",
            P3: "rebel",
            P4: "rebel",
            P5: "rebel",
            P6: "loyalist",
            P7: "loyalist",
            P8: "renegade",
        },
        hand_counts={P2: 4, P3: 4, P4: 4, P5: 4, P8: 4},
        equip_counts={P2: 2, P3: 2, P4: 2, P5: 2, P8: 2},
        own_hand=(
            VisibleCard(CardId(1), "无懈可击", "spade", 11),
            VisibleCard(CardId(2), "杀", "club", 2),
        ),
    )
    choice = ChoiceView(
        "subset",
        "选择一张弃置",
        options=(
            OptionView("nullify", "保留价值高", action=_discard("无懈可击")),
            OptionView("slash", "普通进攻牌", action=_discard("杀")),
        ),
        minimum=1,
        maximum=1,
    )
    without_threat = BeliefStructuredPolicy(
        resource_model=None,
        behavior_models=(),
        threat_model=None,
    )
    with_threat = BeliefStructuredPolicy(
        resource_model=None,
        behavior_models=(),
        threat_model=DEFAULT_PUBLIC_THREAT_MODEL,
    )

    assert run_policy(without_threat, observation, _request(), choice) == Selection(
        "list",
        items=(pick("nullify"),),
    )
    assert run_policy(with_threat, observation, _request(), choice) == Selection(
        "list",
        items=(pick("slash"),),
    )
    assert with_threat.telemetry.decisions[-1].sources == (DEFAULT_PUBLIC_THREAT_MODEL.source,)
    custom = BeliefStructuredPolicy(
        resource_model=None,
        behavior_models=(),
        threat_model=PublicThreatModel(version="2", survival_retention_weight=0.0),
    )
    assert "+threat:sgs.public-threat@2#" in custom.version
    with pytest.raises(TypeError, match="threat_model"):
        BeliefStructuredPolicy(threat_model=cast(Any, "not-a-model"))


def test_policy_versions_track_threat_model_and_identity_weight_configuration() -> None:
    lighter = PublicThreatModel(threat_target_weight=0.5)
    heavier = PublicThreatModel(threat_target_weight=0.8)
    assert lighter.version == heavier.version == "2"
    assert lighter.source != heavier.source

    base = BeliefStructuredPolicy(
        resource_model=None,
        behavior_models=(),
        threat_model=lighter,
        identity_weight=18.0,
    )
    tuned_threat = BeliefStructuredPolicy(
        resource_model=None,
        behavior_models=(),
        threat_model=heavier,
        identity_weight=18.0,
    )
    tuned_identity = BeliefStructuredPolicy(
        resource_model=None,
        behavior_models=(),
        threat_model=lighter,
        identity_weight=12.0,
    )
    assert len({base.version, tuned_threat.version, tuned_identity.version}) == 3
    assert "+identity_weight:18" in base.version
    assert "+identity_weight:12" in tuned_identity.version
