"""Public cognition contribution for the authored Guo Jia draft 〖胜论〗.

The contribution activates from the observed player's public ``skills`` tuple,
not from a general name or hidden state; granting or revoking 〖胜论〗 at runtime
therefore adds or removes its estimates automatically.
"""

from __future__ import annotations

from experiments.original_designs.guo_jia import SHENG_LUN
from sgs.strategy.cognition import (
    CognitionContext,
    CognitionContribution,
    CognitionEstimate,
    CognitionQuery,
    PlayerAssessmentQuery,
)
from sgs.strategy.content import StrategyPackage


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

SGS_STRATEGY = StrategyPackage(
    name="diy.user-design.guo-jia.strategy",
    version="1",
    cognition=(SHENG_LUN_COGNITION,),
)

__all__ = ["SGS_STRATEGY", "SHENG_LUN_COGNITION"]
