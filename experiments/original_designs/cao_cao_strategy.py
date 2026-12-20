"""Recommended strategy and public cognition for the authored Cao Cao draft.

This strategy-side companion is loaded independently through ``StrategyLoader``
and is never imported by the rule executor or ``RuleBook``.
"""

from __future__ import annotations

from collections.abc import Iterable

from experiments.original_designs.cao_cao import MOU_CI, CaoCao
from sgs.contracts.action import ActionView, SelectCardActionView, UseCardActionView
from sgs.contracts.observation import Observation
from sgs.strategy.cognition import (
    CardValueQuery,
    CognitionContext,
    CognitionContribution,
    CognitionEstimate,
    CognitionQuery,
    PlayerAssessmentQuery,
    TargetResponseQuery,
    TargetValueQuery,
)
from sgs.strategy.content import RecommendedPolicy, StrategyBundle, StrategyPackage
from sgs.strategy.policies.belief import BeliefStructuredPolicy
from sgs.strategy.valuation import DEFAULT_PUBLIC_RESOURCE_MODEL

_SLASH = "杀"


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
        if query.zone == "equipment" and query.operation in {"discard", "select"}:
            return CognitionEstimate(
                7.0,
                0.75,
                "谋刺可见：公开装备可能作为额外攻击材料，保留优先级提高",
            )
        return None
    if isinstance(query, PlayerAssessmentQuery) and query.dimension == "threat":
        if not context.has_visible_skill(query.player, MOU_CI):
            return None
        view = context.player(query.player)
        if view is None or not view.alive:
            return None
        equipment_count = len(view.equipment)
        if equipment_count:
            return CognitionEstimate(
                3.0 + min(equipment_count, 3) * 0.6,
                0.7,
                f"谋刺可见且公开装备区有 {equipment_count} 张牌，额外攻击资源提高威胁",
            )
        return CognitionEstimate(
            0.8,
            0.55,
            "谋刺可见但当前没有公开装备材料，保留较低的潜在威胁估计",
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
        view = context.player(query.target)
        if view is None or not view.equipment:
            return None
        return CognitionEstimate(
            1.5,
            0.6,
            "目标拥有谋刺且装备区公开有牌，压制其后续攻击资源的优先级提高",
        )
    return None


MOU_CI_COGNITION = CognitionContribution(
    contribution_id="diy.user_design.cao_cao.mou_ci.cognition",
    version="2",
    skill_id=MOU_CI,
    evaluate=_mou_ci_cognition,
)


class CaoCaoRecommendedPolicy(BeliefStructuredPolicy):
    """Author-recommended policy composing identity beliefs with Mou Ci priorities."""

    policy_id = "diy.user-design.cao-cao.recommended"

    def __init__(
        self,
        *,
        contributions: Iterable[CognitionContribution] | None = None,
    ) -> None:
        selected = (MOU_CI_COGNITION,) if contributions is None else tuple(contributions)
        super().__init__(
            contributions=selected,
            resource_model=DEFAULT_PUBLIC_RESOURCE_MODEL,
        )

    @classmethod
    def from_bundle(cls, bundle: StrategyBundle) -> CaoCaoRecommendedPolicy:
        return cls(contributions=bundle.cognition_for(MOU_CI))

    @property
    def version(self) -> str:
        return f"4+{super().version}"

    def _action_score(self, observation: Observation, action: ActionView) -> int:
        base = super()._action_score(observation, action)
        observer = next(
            (view for view in observation.players if view.id == observation.observer),
            None,
        )
        if observer is None or str(MOU_CI) not in observer.skills:
            return base
        if (
            isinstance(action, UseCardActionView)
            and action.source_skill == str(MOU_CI)
            and any(target != int(observation.observer) for target in action.targets)
        ):
            return base + 18
        if (
            isinstance(action, SelectCardActionView)
            and action.zone == "equipment"
            and action.card is not None
            and action.intent in {"discard", "select"}
        ):
            return base + 12
        return base


SGS_STRATEGY = StrategyPackage(
    name="diy.user-design.cao-cao.strategy",
    version="4",
    cognition=(MOU_CI_COGNITION,),
    recommended_policies=(
        RecommendedPolicy(
            general_id=CaoCao.id,
            policy_id=CaoCaoRecommendedPolicy.policy_id,
            version="4",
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
