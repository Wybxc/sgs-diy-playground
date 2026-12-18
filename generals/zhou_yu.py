"""周瑜：英姿（锁定技；夹具以摸牌数的通用修正验证）。"""

from __future__ import annotations

from sgs.contracts.ids import SkillId
from sgs.rules.sdk import General, ModifierOp, ModifierSpec, Skill

YINGZI = SkillId("standard.yingzi")


class ZhouYu(General):
    id = "standard.zhou_yu"
    name = "周瑜"
    faction = "吴"
    gender = "male"
    max_health = 3

    yingzi_skill = Skill("英姿", id=YINGZI)

    @yingzi_skill.modifier()
    def yingzi() -> ModifierSpec:
        return ModifierSpec(
            key="draw_count",
            layer=0,
            priority=0,
            op=ModifierOp.ADD,
            value=1,
            reason="英姿：摸牌阶段多摸一张牌",
        )
