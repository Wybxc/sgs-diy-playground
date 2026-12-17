"""孙权：制衡（出牌阶段限一次的主动技；君主技救援不在双人切片内）。"""

from __future__ import annotations

from sgs.contracts.ids import PlayerId, SkillId
from sgs.rules.domain import BoundPlayer, RuleContext
from sgs.rules.sdk import (
    ONCE_PER_TURN_COUNTER,
    ActiveOffer,
    CardZone,
    General,
    OncePerTurn,
    SelectedCards,
    SelectOwnCards,
    active_execute,
    active_offers,
)

ZHIHENG = SkillId("standard.zhiheng")
TURN_USED = ONCE_PER_TURN_COUNTER


class SunQuan(General):
    id = "standard.sun_quan"
    name = "孙权"
    faction = "吴"
    max_health = 4

    @active_offers(ZHIHENG, "制衡")
    def zhiheng_offers(
        self, ctx: RuleContext, player: PlayerId, instance: int
    ) -> tuple[ActiveOffer, ...]:
        if not ctx.is_play_phase(player):
            return ()
        if not ctx.hand(player) and not ctx.equipment(player):
            return ()
        return (ActiveOffer("zhiheng", "制衡：弃置任意张手牌或装备区牌，然后摸等量的牌"),)

    @active_execute(
        ZHIHENG,
        "制衡",
        parameters=SelectOwnCards(
            prompt="制衡：选择任意张手牌或装备区牌弃置，然后摸等量的牌",
            zones=frozenset({CardZone.HAND, CardZone.EQUIPMENT}),
            key="discard",
            options_prompt="制衡：请选择要弃置的牌",
        ),
        limit=OncePerTurn(),
    )
    async def zhiheng_execute(self: BoundPlayer, selected: SelectedCards) -> None:
        # Selection is already accepted, the limit is charged, and this handler
        # was entered by an explicit committed record. Only now pay the cost.
        await self.discard_selected(selected, message="制衡：弃置牌")
        count = len(selected.cards)
        await self.draw(count, message="制衡：摸牌")
        await self.record_use(
            summary="制衡：弃置并摸等量的牌",
            details={"discarded": [int(card) for card in selected.cards], "drawn": count},
        )
