"""Recommended strategy and public cognition for the authored Dong Zhuo draft.

Only the implemented, publicly visible 〖僭极〗 response clause is interpreted
here. The contribution is a replaceable heuristic bound to the stable skill id;
the rule executor never imports this strategy-side package.
"""

from __future__ import annotations

from collections.abc import Iterable

from experiments.original_designs.dong_zhuo import (
    BAO_XI,
    BENG_HUAI,
    JIAN_JI,
    RU_JING,
    DongZhuo,
)
from sgs.contracts.action import ActionView, UseCardActionView
from sgs.contracts.observation import Observation, PlayerView
from sgs.strategy.cognition import (
    CognitionContext,
    CognitionContribution,
    CognitionEstimate,
    CognitionQuery,
    PlayerAssessmentQuery,
    TargetValueQuery,
)
from sgs.strategy.content import RecommendedPolicy, StrategyBundle, StrategyPackage
from sgs.strategy.policies.belief import BeliefStructuredPolicy
from sgs.strategy.threat import target_relation_direction
from sgs.strategy.valuation import DEFAULT_PUBLIC_RESOURCE_MODEL


def _jian_ji_cognition(
    context: CognitionContext, query: CognitionQuery
) -> CognitionEstimate | None:
    if isinstance(query, PlayerAssessmentQuery):
        if query.dimension != "threat":
            return None
        if not context.has_visible_skill(query.player, JIAN_JI):
            return None
        holder = context.player(query.player)
        if holder is None or not holder.alive:
            return None
        suppressed = sum(
            1
            for other in context.living_players()
            if other.id != holder.id and other.max_health <= holder.max_health
        )
        return CognitionEstimate(
            1.5 + min(suppressed, 4) * 0.6,
            0.65,
            f"僭极可见：{suppressed} 名存活对手体力上限不超过持有者，"
            "其用牌时的响应压制提高威胁估计",
        )
    if isinstance(query, TargetValueQuery):
        if query.target == query.actor:
            return None
        if not isinstance(query.action, UseCardActionView):
            return None
        if query.action.user != int(query.actor):
            return None
        if target_relation_direction(query.action.name) <= 0:
            return None
        if not context.has_visible_skill(query.actor, JIAN_JI):
            return None
        actor = context.player(query.actor)
        target = context.player(query.target)
        if actor is None or target is None or not actor.alive or not target.alive:
            return None
        if target.max_health > actor.max_health:
            return None
        return CognitionEstimate(
            3.0,
            0.7,
            "僭极可见且目标体力上限不超过使用者：目标不可响应此牌，攻击目标净效果估值上调",
        )
    return None


JIAN_JI_COGNITION = CognitionContribution(
    contribution_id="diy.user_design.dong_zhuo.jian_ji.cognition",
    version="1",
    skill_id=JIAN_JI,
    evaluate=_jian_ji_cognition,
)


def _dong_zhuo_cross_skill_cognition(
    context: CognitionContext, query: CognitionQuery
) -> CognitionEstimate | None:
    """Read visible skill composition without turning rule assumptions into facts."""

    if not isinstance(query, PlayerAssessmentQuery) or query.dimension != "growth":
        return None
    if not context.has_general(query.player, DongZhuo.id):
        return None
    view = context.player(query.player)
    if view is None or not view.alive:
        return None
    skills = context.visible_skills(query.player)
    if BAO_XI in skills and RU_JING in skills and BENG_HUAI not in skills:
        rivals = tuple(
            other
            for other in context.living_players()
            if other.id != view.id and other.max_health >= view.max_health
        )
        if not rivals:
            return CognitionEstimate(
                4.0,
                0.65,
                "入京条件已由公开体力上限满足且尚未觉醒：跨技能更替带来较高成长估计",
            )
        return None
    if BENG_HUAI in skills and JIAN_JI in skills:
        return CognitionEstimate(
            -0.8,
            0.55,
            "崩坏与僭极同时公开：觉醒后的持续体力消耗降低后续成长估计",
        )
    return None


DONG_ZHUO_CROSS_SKILL_COGNITION = CognitionContribution.for_general(
    contribution_id="diy.user_design.dong_zhuo.cross_skill.cognition",
    version="1",
    general_id=DongZhuo.id,
    evaluate=_dong_zhuo_cross_skill_cognition,
)


def _has_target_within_cap_budget(
    observation: Observation,
    observer: PlayerView,
    targets: tuple[int, ...],
) -> bool:
    players = {view.id: view for view in observation.players}
    return any(
        target != observer.id
        and (view := players.get(target)) is not None
        and view.alive
        and view.max_health <= observer.max_health
        for target in targets
    )


class DongZhuoRecommendedPolicy(BeliefStructuredPolicy):
    """Author-recommended policy composing public beliefs with 〖僭极〗 priorities."""

    policy_id = "diy.user-design.dong-zhuo.recommended"

    def __init__(
        self,
        *,
        contributions: Iterable[CognitionContribution] | None = None,
    ) -> None:
        selected = (
            (JIAN_JI_COGNITION, DONG_ZHUO_CROSS_SKILL_COGNITION)
            if contributions is None
            else tuple(contributions)
        )
        super().__init__(
            contributions=selected,
            resource_model=DEFAULT_PUBLIC_RESOURCE_MODEL,
        )

    @classmethod
    def from_bundle(cls, bundle: StrategyBundle) -> DongZhuoRecommendedPolicy:
        return cls(
            contributions=(
                *bundle.cognition_for(JIAN_JI),
                *bundle.cognition_for_general(DongZhuo.id),
            )
        )

    @property
    def version(self) -> str:
        return f"2+{super().version}"

    def _action_score(self, observation: Observation, action: ActionView) -> int:
        base = super()._action_score(observation, action)
        if not isinstance(action, UseCardActionView):
            return base
        observer = next(
            (view for view in observation.players if view.id == observation.observer),
            None,
        )
        if observer is None or str(JIAN_JI) not in observer.skills:
            return base
        if action.user != int(observer.id) or target_relation_direction(action.name) <= 0:
            return base
        return (
            base + 12
            if _has_target_within_cap_budget(observation, observer, action.targets)
            else base
        )


SGS_STRATEGY = StrategyPackage(
    name="diy.user-design.dong-zhuo.strategy",
    version="2",
    cognition=(JIAN_JI_COGNITION, DONG_ZHUO_CROSS_SKILL_COGNITION),
    recommended_policies=(
        RecommendedPolicy(
            general_id=DongZhuo.id,
            policy_id=DongZhuoRecommendedPolicy.policy_id,
            version="2",
            factory=DongZhuoRecommendedPolicy,
            bundle_factory=DongZhuoRecommendedPolicy.from_bundle,
        ),
    ),
)

__all__ = [
    "DONG_ZHUO_CROSS_SKILL_COGNITION",
    "JIAN_JI_COGNITION",
    "SGS_STRATEGY",
    "DongZhuoRecommendedPolicy",
]
