"""标准/標曹操：奸雄（已实现）与护驾（尚未实现，部分参考类）。

奸雄：当拥有者受到伤害后，可选择获得此伤害管道的牌对应的全部实体牌。
标准/標护驾的主公技特殊使用/打出流程尚未实现，因此本类当前只声明奸雄，
不冒充完整标准/標曹操。
"""

from __future__ import annotations

from sgs.contracts.ids import SkillId
from sgs.rules.domain import DAMAGE_AFTER, BoundPlayer, Damage
from sgs.rules.sdk import General, Skill

JIANXIONG = SkillId("standard.jianxiong")

_JIANXIONG_TRIGGER = DAMAGE_AFTER.where(
    lambda self, event: bool(
        event.target == self.id and self.alive and self.damage_channel_cards(event)
    )
)


class CaoCao(General):
    id = "standard.cao_cao"
    name = "曹操"
    faction = "魏"
    gender = "male"
    max_health = 4

    jianxiong_skill = Skill("奸雄", id=JIANXIONG)

    @jianxiong_skill.trigger(_JIANXIONG_TRIGGER)
    async def jianxiong(self: BoundPlayer, event: Damage) -> None:
        if not self.alive or event.target != self.id:
            return
        if not self.damage_channel_cards(event):
            return
        if not await self.invoke(
            "是否发动【奸雄】获得造成此伤害的牌对应的所有实体牌？",
            accept_label="发动【奸雄】",
            decline_label="不发动",
            key="activate",
        ):
            return
        if not self.alive:
            return
        await self.obtain_damage_channel_cards(
            event,
            message="奸雄：获得此伤害管道的全部实体牌",
        )
