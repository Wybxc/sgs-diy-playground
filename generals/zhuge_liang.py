"""标准/標诸葛亮：空城（已实现）与观星（尚未实现，部分参考类）。

空城为锁定技：没有手牌的拥有者不是【杀】和【决斗】的合法目标。标准/標
观星的私有牌堆顶查看与顶/底排列接口尚未实现，因此本类当前只声明空城，
不冒充完整标准/標诸葛亮。
"""

from __future__ import annotations

from sgs.contracts.ids import SkillId
from sgs.rules.domain import BoundPlayer, TargetQuery, TargetRuleOp
from sgs.rules.sdk import General, Skill, SkillTag

KONGCHENG = SkillId("standard.kongcheng")


class ZhugeLiang(General):
    id = "standard.zhuge_liang"
    name = "诸葛亮"
    faction = "蜀"
    gender = "male"
    max_health = 3

    kongcheng_skill = Skill("空城", id=KONGCHENG, tags=(SkillTag.LOCKED,))

    @kongcheng_skill.target_rule(
        layer=0,
        priority=0,
        effect=TargetRuleOp.FORBID,
        reason="空城：没有手牌时不是【杀】或【决斗】的合法目标",
    )
    def kongcheng(self: BoundPlayer, query: TargetQuery) -> bool:
        return bool(
            query.target.id == self.id
            and query.target.hand_count == 0
            and query.name in {"杀", "火杀", "雷杀", "决斗"}
        )
