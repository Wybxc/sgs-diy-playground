"""周瑜：英姿（摸牌阶段可选 +1）与反间（出牌阶段限一次的手牌选择与伤害）。"""

from __future__ import annotations

from typing import Any

from sgs.contracts.ids import SkillId
from sgs.rules.domain import (
    DRAW_PHASE_BODY,
    PHASE_END,
    BoundPlayer,
    Exactly,
    RuleEffectUntil,
    Suit,
    select,
)
from sgs.rules.sdk import General, ModifierOp, ModifierSpec, OncePerPhase, Skill

YINGZI = SkillId("standard.yingzi")
FANJIAN = SkillId("standard.fanjian")
_SUIT_LABELS = {
    Suit.SPADE: "黑桃",
    Suit.HEART: "红桃",
    Suit.CLUB: "梅花",
    Suit.DIAMOND: "方块",
}


def _is_owner_draw_phase(owner: BoundPlayer, event: Any) -> bool:
    return bool(event.actor == owner.id and event.payload.get("phase") == "draw")


class ZhouYu(General):
    id = "standard.zhou_yu"
    name = "周瑜"
    faction = "吴"
    gender = "male"
    max_health = 3

    yingzi_skill = Skill("英姿", id=YINGZI)
    fanjian_skill = Skill("反间", id=FANJIAN)

    @yingzi_skill.trigger(DRAW_PHASE_BODY.where(_is_owner_draw_phase))
    async def yingzi(self: BoundPlayer, event: Any) -> None:
        del event
        if not self.alive:
            return
        accepted = await self.invoke(
            "是否发动【英姿】令额定摸牌数+1？",
            accept_label="发动【英姿】",
            decline_label="不发动",
            key="activate",
        )
        if not accepted:
            return
        await self.apply_rule_effect(
            ModifierSpec(
                key="draw_count",
                layer=0,
                priority=0,
                op=ModifierOp.ADD,
                value=1,
                reason="英姿：摸牌阶段额定摸牌数+1",
            ),
            until=RuleEffectUntil(PHASE_END.timing, subject=self.id),
        )

    @fanjian_skill.active(
        offer="反间：令一名其他角色选择一种花色，其展示并获得你的一张手牌；若花色不同，你对其造成1点普通伤害",
        when=lambda self: (
            self.is_play_phase()
            and bool(self.hand)
            and any(
                member.alive and member.hp > 0 and member.id != self.id for member in self.players
            )
        ),
        parameters=select(
            lambda owner: tuple(
                member
                for member in owner.players
                if member.alive and member.hp > 0 and member.id != owner.id
            ),
            count=Exactly(1),
            prompt="反间：选择一名其他角色",
            options_prompt="反间：请选择目标角色",
            label=lambda member: member.name,
            key="target",
            optional=True,
        ),
        limit=OncePerPhase(),
    )
    async def fanjian(self: BoundPlayer, selected: tuple[BoundPlayer, ...]) -> None:
        if not self.alive or not self.hand:
            return
        target = self.player(selected[0].id)
        if not target.alive or target.hp <= 0:
            return
        suit_choice = await target.select(
            select(
                tuple(Suit),
                count=Exactly(1),
                prompt="反间：选择一种花色",
                options_prompt="反间：请选择一种花色",
                label=lambda suit: _SUIT_LABELS[suit],
                key="suit",
            )
        )
        if suit_choice is None:
            return
        chosen_suit = suit_choice[0]
        if not self.hand or not target.alive or target.hp <= 0:
            return
        card = await target.select_hidden_hand_card(
            self,
            prompt="反间：选择周瑜的一张手牌",
            key="card",
            intent="reveal",
        )
        if not target.alive or target.hp <= 0 or card not in self.hand:
            return
        await target.reveal_hand_card(
            card,
            from_player=self,
            message="反间：展示周瑜的一张手牌",
        )
        if not target.alive or target.hp <= 0 or card not in self.hand:
            return
        await target.obtain_hand_card(
            card,
            from_player=self,
            message="反间：获得展示的牌",
        )
        if not target.alive or target.hp <= 0 or card not in target.hand:
            return
        if self.card(card).suit != chosen_suit.value:
            await self.damage(target, 1)
