"""标准/標郭嘉：天妒（已实现）与遗计（尚未实现，部分参考类）。

天妒：当拥有者的判定结果确定后，可选择获得本次判定牌。标准/標郭嘉的
遗计需要将牌堆顶两张牌私有扣置并分配，其通用私有看牌与转交接口尚未实现，
因此本类当前仅声明天妒，不冒充完整标准/標郭嘉。
"""

from __future__ import annotations

from sgs.contracts.ids import SkillId
from sgs.rules.domain import (
    JUDGMENT_RESULT,
    BoundPlayer,
    Judgment,
    PublicSourceZone,
)
from sgs.rules.sdk import General, Skill

TIANDU = SkillId("standard.tiandu")


class GuoJia(General):
    id = "standard.guo_jia"
    name = "郭嘉"
    faction = "魏"
    gender = "male"
    max_health = 3

    tiandu_skill = Skill("天妒", id=TIANDU)

    @tiandu_skill.trigger(JUDGMENT_RESULT.where(lambda self, event: event.player == self.id))
    async def tiandu(self: BoundPlayer, event: Judgment) -> None:
        if not self.alive:
            return
        accepted = await self.invoke(
            "是否发动【天妒】获得本次判定牌？",
            accept_label="发动【天妒】",
            decline_label="不发动",
            key="activate",
        )
        if not accepted:
            return
        if not self.alive:
            return
        await self.obtain_card(
            event.card,
            from_zone=PublicSourceZone.PROCESSING,
            message="天妒：获得本次判定牌",
        )
