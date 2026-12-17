"""黄盖：苦肉（出牌阶段可重复使用；失去体力不是受到伤害）。"""

from __future__ import annotations

from sgs.contracts.ids import PlayerId, SkillId
from sgs.rules.domain import BoundPlayer, RuleContext, RuleViolation
from sgs.rules.sdk import ActiveOffer, General, active_execute, active_offers

KUROU = SkillId("standard.kurou")


class HuangGai(General):
    id = "standard.huang_gai"
    name = "黄盖"
    faction = "吴"
    max_health = 4

    @active_offers(KUROU, "苦肉")
    def kurou_offers(
        self, ctx: RuleContext, player: PlayerId, instance: int
    ) -> tuple[ActiveOffer, ...]:
        del instance
        if not ctx.is_play_phase(player) or not ctx.is_alive(player):
            return ()
        return (ActiveOffer("kurou", "苦肉：失去1点体力，然后摸两张牌"),)

    @active_execute(KUROU, "苦肉")
    async def kurou_execute(self: BoundPlayer, offer: ActiveOffer) -> None:
        del offer
        if not self.is_play_phase():
            msg = "苦肉 can only be activated in the owner's play phase"
            raise RuleViolation(msg)
        await self.lose_health(1, message="苦肉：失去1点体力")
        await self.record_use(
            summary="苦肉：失去1点体力",
            details={"health": self.hp, "alive": self.alive},
        )
        if self.alive:
            await self.draw(2, message="苦肉：摸两张牌")
