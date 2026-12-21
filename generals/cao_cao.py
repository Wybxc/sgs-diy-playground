"""标准/標曹操：奸雄与护驾。

奸雄：当拥有者受到伤害后，可选择获得此伤害管道的牌对应的全部实体牌。
护驾：主公技，当拥有者并非因回应〖护驾〗而需要使用或打出【闪】时，可令
其他魏势力角色选择是否提供【闪】；提供的牌视为由曹操使用或打出。
"""

from __future__ import annotations

from sgs.contracts.ids import SkillId
from sgs.rules.domain import DAMAGE_AFTER, BoundPlayer, CardOperation, CardRequest, Damage
from sgs.rules.sdk import General, Skill, SkillTag

JIANXIONG = SkillId("standard.jianxiong")
HUJIA = SkillId("standard.hujia")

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
    hujia_skill = Skill("护驾", id=HUJIA, tags=(SkillTag.LORD,))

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

    @hujia_skill.response_assist(
        names=frozenset(("闪",)),
        operations=frozenset((CardOperation.USE, CardOperation.PLAY)),
        reason="护驾：其他魏势力角色可提供【闪】",
    )
    def hujia(self: BoundPlayer, helper: BoundPlayer, request: CardRequest) -> bool:
        del request
        return bool(self.alive and helper.alive and helper.id != self.id and helper.faction == "魏")
