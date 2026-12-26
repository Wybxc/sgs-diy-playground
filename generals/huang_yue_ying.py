"""黄月英：集智（使用非延时锦囊时可选摸牌）与奇才（锦囊无距离限制）。"""

from __future__ import annotations

from sgs.contracts.ids import SkillId
from sgs.rules.domain import (
    CARD_USE_OPENED,
    TRICK_DISTANCE_LIMIT_KEY,
    BoundPlayer,
    CardOperation,
    CardUseOpened,
)
from sgs.rules.sdk import General, ModifierOp, ModifierSpec, Skill, SkillTag

JI_ZHI = SkillId("standard.jizhi")
QI_CAI = SkillId("standard.qicai")

_NON_DELAYED_TRICKS = frozenset(
    {
        "过河拆桥",
        "顺手牵羊",
        "决斗",
        "借刀杀人",
        "无中生有",
        "无懈可击",
        "万箭齐发",
        "南蛮入侵",
        "桃园结义",
        "五谷丰登",
        "火攻",
        "铁索连环",
    }
)


def _is_owner_normal_trick_use(owner: BoundPlayer, event: CardUseOpened) -> bool:
    return bool(
        owner.alive
        and event.user == owner.id
        and event.operation is CardOperation.USE
        and event.name in _NON_DELAYED_TRICKS
    )


class HuangYueYing(General):
    id = "standard.huang_yue_ying"
    name = "黄月英"
    faction = "蜀"
    gender = "female"
    max_health = 3

    jizhi_skill = Skill("集智", id=JI_ZHI)
    qicai_skill = Skill("奇才", id=QI_CAI, tags=(SkillTag.LOCKED,))

    @jizhi_skill.trigger(CARD_USE_OPENED.where(_is_owner_normal_trick_use))
    async def jizhi(self: BoundPlayer, event: CardUseOpened) -> None:
        del event
        if not await self.invoke(
            "是否发动【集智】摸一张牌？",
            accept_label="发动【集智】",
            decline_label="不发动",
            key="activate",
        ):
            return
        if not self.alive:
            return
        await self.draw(1, message="集智：摸一张牌")

    @qicai_skill.modifier()
    def qicai() -> ModifierSpec:
        return ModifierSpec(
            key=TRICK_DISTANCE_LIMIT_KEY,
            layer=0,
            priority=0,
            op=ModifierOp.UNLIMITED,
            value=0,
            reason="奇才：使用锦囊牌无距离限制",
        )
