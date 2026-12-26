"""Public cognition contributions for the authored Guo Jia draft.

Contributions activate from the observed player's public ``skills`` tuple, not
from a general name or hidden state; granting or revoking 〖胜论〗 or 〖遗计〗
at runtime therefore adds or removes associated estimates automatically.
"""

from __future__ import annotations

from sgs.contracts.action import UseActiveActionView
from sgs.contracts.ids import SkillId
from sgs.strategy.cognition import (
    ActionValueQuery,
    CognitionContext,
    CognitionContribution,
    CognitionEstimate,
    CognitionQuery,
    PlayerAssessmentQuery,
)
from sgs.strategy.content import StrategyPackage

# Public references only. The strategy can be loaded without importing the rules.
GENERAL_ID = "diy.user_design.guo_jia"
SHENG_LUN = SkillId(f"{GENERAL_ID}.sheng_lun")
YI_JI = SkillId(f"{GENERAL_ID}.yi_ji")


def _sheng_lun_cognition(
    context: CognitionContext, query: CognitionQuery
) -> CognitionEstimate | None:
    if not isinstance(query, PlayerAssessmentQuery):
        return None
    if not context.has_visible_skill(query.player, SHENG_LUN):
        return None
    view = context.player(query.player)
    if view is None or not view.alive:
        return None
    if query.dimension == "growth":
        return CognitionEstimate(
            6.0,
            0.7,
            "胜论可见：永久技能持有带来持续成长与潜在额外回合价值",
        )
    if query.dimension == "threat":
        return CognitionEstimate(
            1.5,
            0.55,
            "胜论可见：成长潜力提高未来威胁的启发式估计",
        )
    return None


SHENG_LUN_COGNITION = CognitionContribution(
    contribution_id="diy.user_design.guo_jia.sheng_lun.cognition",
    version="1",
    skill_id=SHENG_LUN,
    evaluate=_sheng_lun_cognition,
)


def _yi_ji_cognition(context: CognitionContext, query: CognitionQuery) -> CognitionEstimate | None:
    if not isinstance(query, ActionValueQuery):
        return None
    if not context.has_visible_skill(query.actor, YI_JI):
        return None
    action = query.action.typed()
    if not isinstance(action, UseActiveActionView) or action.skill != str(YI_JI):
        return None
    owner = context.player(query.actor)
    if owner is None or not owner.alive:
        return None
    if owner.max_health <= 1:
        return CognitionEstimate(
            -120.0,
            0.9,
            "遗计可见：体力上限为1时发动会先授予胜论，再将上限减至0并直接死亡",
        )
    return None


YI_JI_COGNITION = CognitionContribution(
    contribution_id="diy.user_design.guo_jia.yi_ji.cognition",
    version="1",
    skill_id=YI_JI,
    evaluate=_yi_ji_cognition,
)

SGS_STRATEGY = StrategyPackage(
    name="diy.user-design.guo-jia.strategy",
    version="3",
    cognition=(SHENG_LUN_COGNITION, YI_JI_COGNITION),
)

__all__ = ["SGS_STRATEGY", "SHENG_LUN_COGNITION", "YI_JI_COGNITION"]
