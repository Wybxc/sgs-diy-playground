"""周瑜：英姿（摸牌阶段可令额定摸牌数 +1）。"""

from __future__ import annotations

from typing import Any

from sgs.contracts.ids import SkillId
from sgs.rules.domain import PHASE_END, PHASE_START, BoundPlayer, RuleEffectUntil
from sgs.rules.sdk import General, ModifierOp, ModifierSpec, Skill

YINGZI = SkillId("standard.yingzi")


def _is_owner_draw_phase(owner: BoundPlayer, event: Any) -> bool:
    return bool(event.actor == owner.id and event.payload.get("phase") == "draw")


class ZhouYu(General):
    id = "standard.zhou_yu"
    name = "周瑜"
    faction = "吴"
    gender = "male"
    max_health = 3

    yingzi_skill = Skill("英姿", id=YINGZI)

    @yingzi_skill.trigger(PHASE_START.where(_is_owner_draw_phase))
    async def yingzi(self: BoundPlayer, event: Any) -> None:
        del event
        if not self.alive:
            return
        accepted = await self.invoke(
            "是否发动【英姿】令额定摸牌数+1？",
            accept_label="发动【英姿】",
            decline_label="不发动",
            key="activate",
        )
        if not accepted:
            return
        await self.apply_rule_effect(
            ModifierSpec(
                key="draw_count",
                layer=0,
                priority=0,
                op=ModifierOp.ADD,
                value=1,
                reason="英姿：摸牌阶段额定摸牌数+1",
            ),
            until=RuleEffectUntil(PHASE_END.timing, subject=self.id),
        )
