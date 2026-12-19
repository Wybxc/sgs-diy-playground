"""Original synthetic mechanic: public-state comparison in a response rule.

Scale Arbiter's active skill 僭极 installs an independent temporary response
prohibition for the rest of the current phase. Its predicate reads only the
typed public source/responder snapshots: a responding character whose current
maximum health exceeds that of the source of the card use cannot respond to
that source's cards. The rule ends at the shared phase.end semantic milestone.
"""

from __future__ import annotations

from sgs.contracts.ids import SkillId
from sgs.rules.authoring import (
    PHASE_END,
    BoundPlayer,
    General,
    OncePerTurn,
    ResponseRuleModifier,
    ResponseRuleOp,
    RuleEffectUntil,
    Skill,
)
from sgs.rules.sdk import ExtensionPackage

JIAN_JI = SkillId("diy.original.scale_arbiter.jian_ji")


class ScaleArbiter(General):
    id = "diy.original.scale_arbiter"
    name = "衡焰师"
    faction = "原创"
    max_health = 3

    jian_ji = Skill("僭极", id=JIAN_JI)

    @jian_ji.active(
        offer="僭极：本阶段内，体力上限高于你的角色不能响应你的牌",
        when=lambda self: self.is_play_phase(),
        limit=OncePerTurn(),
    )
    async def jian_ji_now(self: BoundPlayer) -> None:
        owner = self.id
        effect = await self.apply_rule_effect(
            ResponseRuleModifier(
                op=ResponseRuleOp.FORBID,
                when=lambda query: (
                    query.source is not None
                    and query.source.id == owner
                    and query.responder.max_health > query.source.max_health
                ),
                layer=10,
                priority=0,
                reason="僭极：体力上限压制",
            ),
            until=RuleEffectUntil(PHASE_END.timing, subject=owner),
        )
        await self.record_use(
            summary="僭极：建立持续至本阶段结束的体力上限响应压制",
            details={"rule_effect": int(effect.id)},
        )


SGS_EXTENSION = ExtensionPackage.from_generals(
    name="diy.original.scale-arbiter",
    version="1",
    generals=(ScaleArbiter,),
)

__all__ = ["JIAN_JI", "SGS_EXTENSION", "ScaleArbiter"]
