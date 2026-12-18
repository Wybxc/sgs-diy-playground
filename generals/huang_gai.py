"""黄盖：苦肉（出牌阶段可重复使用；失去体力不是受到伤害）。"""

from __future__ import annotations

from sgs.contracts.ids import SkillId
from sgs.rules.domain import BoundPlayer
from sgs.rules.sdk import General, Skill

KUROU = SkillId("standard.kurou")


class HuangGai(General):
    id = "standard.huang_gai"
    name = "黄盖"
    faction = "吴"
    gender = "male"
    max_health = 4

    kurou_skill = Skill("苦肉", id=KUROU)

    @kurou_skill.active(
        offer="苦肉：失去1点体力，然后摸两张牌",
        when=lambda self: self.is_play_phase(),
    )
    async def kurou(self: BoundPlayer) -> None:
        await self.lose_health(1, message="苦肉：失去1点体力")
        await self.record_use(
            summary="苦肉：失去1点体力",
            details={"health": self.hp, "alive": self.alive},
        )
        if self.alive:
            await self.draw(2, message="苦肉：摸两张牌")
