"""Recommended strategy and public cognition for the authored Cao Cao design.

This strategy-side companion is loaded independently through ``StrategyLoader``
and is never imported by the rule executor or ``RuleBook``.
"""

from __future__ import annotations

from collections.abc import Iterable

from sgs.contracts.action import UseCardActionView
from sgs.contracts.cards import CardKind
from sgs.contracts.ids import PlayerId, SkillId
from sgs.strategy.cognition import (
    CardValueQuery,
    CognitionContext,
    CognitionContribution,
    CognitionEngine,
    CognitionEstimate,
    CognitionQuery,
    PlayerAssessmentQuery,
    TargetResponseQuery,
    TargetValueQuery,
)
from sgs.strategy.content import RecommendedPolicy, StrategyBundle, StrategyPackage
from sgs.strategy.policies.belief import BeliefStructuredPolicy
from sgs.strategy.valuation import DEFAULT_PUBLIC_RESOURCE_MODEL

# Public references only. The strategy can be loaded without importing the rules.
GENERAL_ID = "diy.user_design.cao_cao"
MOU_CI = SkillId(f"{GENERAL_ID}.mou_ci")

_SLASH = "杀"


def _visible_equipment_assets(context: CognitionContext, player: PlayerId) -> int:
    """Count only equipment cards visible to the observer's current legal view."""

    view = context.player(player)
    if view is None or not view.alive:
        return 0
    public = len(view.equipment)
    visible_hand = (
        0 if view.hand is None else sum(1 for card in view.hand if card.kind == CardKind.EQUIPMENT)
    )
    return public + visible_hand


def _mou_ci_cognition(context: CognitionContext, query: CognitionQuery) -> CognitionEstimate | None:
    if isinstance(query, CardValueQuery):
        if not context.has_visible_skill(query.owner, MOU_CI):
            return None
        if query.source_skill == str(MOU_CI) and query.operation == "use":
            return CognitionEstimate(
                9.0,
                0.85,
                "谋刺可见：可将公开装备材料转为额外攻击牌，本次转化估值提高",
            )
        owner_view = context.player(query.owner)
        is_visible_hand_equipment = (
            query.zone == "hand"
            and owner_view is not None
            and owner_view.hand is not None
            and any(
                card.name == query.name and card.kind == CardKind.EQUIPMENT
                for card in owner_view.hand
            )
        )
        if query.operation in {"discard", "select"} and (
            query.zone == "equipment" or is_visible_hand_equipment
        ):
            return CognitionEstimate(
                7.0,
                0.75,
                "谋刺可见：可见装备牌可能作为额外攻击材料，保留优先级提高",
            )
        return None
    if isinstance(query, PlayerAssessmentQuery) and query.dimension == "threat":
        if not context.has_visible_skill(query.player, MOU_CI):
            return None
        view = context.player(query.player)
        if view is None or not view.alive:
            return None
        equipment_count = _visible_equipment_assets(context, query.player)
        if equipment_count:
            return CognitionEstimate(
                3.0 + min(equipment_count, 3) * 0.6,
                0.7,
                f"谋刺可见且当前可见装备牌有 {equipment_count} 张，额外攻击资源提高威胁",
            )
        return CognitionEstimate(
            0.8,
            0.55,
            "谋刺可见但当前没有可见装备材料，保留较低的潜在威胁估计",
        )
    if isinstance(query, TargetResponseQuery):
        if query.actor == query.target or not context.has_visible_skill(query.actor, MOU_CI):
            return None
        action = query.action
        if (
            isinstance(action, UseCardActionView)
            and action.user == int(query.actor)
            and action.source_skill == str(MOU_CI)
            and action.name == _SLASH
        ):
            return CognitionEstimate(
                0.05,
                0.9,
                "谋刺可见且本次【杀】由谋刺转化：公开装备攻击的预期响应风险显著降低",
            )
        return None
    if (
        isinstance(query, TargetValueQuery)
        and query.target != query.actor
        and isinstance(query.action, UseCardActionView)
        and query.action.name == _SLASH
    ):
        if not context.has_visible_skill(query.target, MOU_CI):
            return None
        if not _visible_equipment_assets(context, query.target):
            return None
        return CognitionEstimate(
            1.5,
            0.6,
            "目标拥有谋刺且当前可见装备牌，压制其后续攻击资源的优先级提高",
        )
    return None


MOU_CI_COGNITION = CognitionContribution(
    contribution_id="diy.user_design.cao_cao.mou_ci.cognition",
    version="3",
    skill_id=MOU_CI,
    evaluate=_mou_ci_cognition,
)


class CaoCaoRecommendedPolicy(BeliefStructuredPolicy):
    """Author-recommended policy composing identity beliefs with Mou Ci priorities."""

    policy_id = "diy.user-design.cao-cao.recommended"

    def __init__(
        self,
        *,
        bundle: StrategyBundle | None = None,
        contributions: Iterable[CognitionContribution] | None = None,
        cognition: CognitionEngine | None = None,
    ) -> None:
        selected = (
            (MOU_CI_COGNITION,)
            if bundle is None and contributions is None and cognition is None
            else contributions
        )
        super().__init__(
            bundle,
            contributions=selected,
            cognition=cognition,
            resource_model=DEFAULT_PUBLIC_RESOURCE_MODEL,
        )

    @classmethod
    def from_bundle(
        cls,
        bundle: StrategyBundle,
        cognition: CognitionEngine | None = None,
    ) -> CaoCaoRecommendedPolicy:
        return cls(bundle=bundle, cognition=cognition)

    @property
    def version(self) -> str:
        return f"6+{super().version}"


SGS_STRATEGY = StrategyPackage(
    name="diy.user-design.cao-cao.strategy",
    version="7",
    cognition=(MOU_CI_COGNITION,),
    recommended_policies=(
        RecommendedPolicy(
            general_id=GENERAL_ID,
            policy_id=CaoCaoRecommendedPolicy.policy_id,
            version="6",
            factory=CaoCaoRecommendedPolicy,
            bundle_factory=CaoCaoRecommendedPolicy.from_bundle,
        ),
    ),
)

__all__ = [
    "MOU_CI_COGNITION",
    "SGS_STRATEGY",
    "CaoCaoRecommendedPolicy",
]
