"""孙权：制衡（出牌阶段限一次的主动技；君主技救援不在双人切片内）。"""

from __future__ import annotations

from sgs.contracts.ids import PlayerId, SkillId
from sgs.rules.domain import RuleContext, RuleViolation
from sgs.rules.sdk import ActiveOffer, General, active_execute, active_offers

ZHIHENG = SkillId("standard.zhiheng")
TURN_USED = "used_this_turn"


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
        if ctx.counter(player, instance, TURN_USED) != 0:
            return ()
        if not ctx.hand(player):
            return ()
        return (ActiveOffer("zhiheng", "制衡：弃置任意张手牌，然后摸等量的牌"),)

    @active_execute(ZHIHENG, "制衡")
    async def zhiheng_execute(
        self,
        ctx: RuleContext,
        player: PlayerId,
        instance: int,
        offer: ActiveOffer,
    ) -> None:
        del offer
        if not ctx.is_play_phase(player):
            msg = "制衡 can only be activated in the owner's play phase"
            raise RuleViolation(msg)
        if ctx.counter(player, instance, TURN_USED) != 0:
            msg = "制衡 has already been used this turn"
            raise RuleViolation(msg)
        hand = ctx.hand(player)
        if not hand:
            msg = "制衡 needs at least one card to discard"
            raise RuleViolation(msg)

        ctx.set_counter(player, instance, TURN_USED, 1)
        chosen = await ctx.discard_hand_cards(
            player,
            count=(1, len(hand)),
            prompt="制衡：选择任意张牌弃置，然后摸等量的牌",
            options_prompt="选择要弃置的牌",
            decision_reason="zhiheng_discard",
            reason="制衡：弃置牌",
            actor=player,
            source_skill=ZHIHENG,
        )
        await ctx.draw_with_recycle(player, len(chosen), reason="制衡：摸牌")
        await ctx.skill_used(
            player,
            instance,
            ZHIHENG,
            summary="制衡：弃置并摸等量的牌",
            details={"discarded": [int(card) for card in chosen], "drawn": len(chosen)},
        )
