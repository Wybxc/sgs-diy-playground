"""标准/標刘备：仁德（已实现）；激将主公技仍待补齐。

仁德：出牌阶段可将至少一张手牌交给一名其他存活角色，可重复发动；
此阶段内因本技能交出的手牌数首次跨过两张时回复 1 点体力。
本类当前只声明已实现的仁德，不冒充完整标准/標刘备。
"""

from __future__ import annotations

from sgs.contracts.ids import SkillId
from sgs.rules.domain import BoundPlayer, Exactly, select
from sgs.rules.sdk import (
    CardZone,
    General,
    SelectedCards,
    SelectOwnCards,
    Skill,
)

LIU_BEI = "standard.liu_bei"
RENDE = SkillId("standard.rende")
_PHASE_COUNTER = "rende_phase"
_GIVEN_COUNTER = "rende_given"


def _can_rende(owner: BoundPlayer) -> bool:
    return bool(
        owner.is_play_phase()
        and owner.hand
        and any(member.alive and member.id != owner.id for member in owner.players)
    )


class LiuBei(General):
    id = LIU_BEI
    name = "刘备"
    faction = "蜀"
    gender = "male"
    max_health = 4

    rende_skill = Skill("仁德", id=RENDE)

    @rende_skill.active(
        offer="仁德：将至少一张手牌交给一名其他角色；本阶段累计交出的牌首次达到两张后回复1点体力",
        when=_can_rende,
        parameters=SelectOwnCards(
            prompt="仁德：选择要交给其他角色的手牌",
            zones=frozenset({CardZone.HAND}),
            key="give",
            options_prompt="仁德：请选择要交出的手牌",
        ),
    )
    async def rende(self: BoundPlayer, selected: SelectedCards) -> None:
        if not self.alive or not self.players:
            return
        phase_mark = self.turn_number * 1_000_000 + self.phase_instance
        if self.counter(_PHASE_COUNTER) != phase_mark:
            await self.set_counter(_PHASE_COUNTER, phase_mark)
            await self.set_counter(_GIVEN_COUNTER, 0)
        before = self.counter(_GIVEN_COUNTER)
        recipients = await self.select(
            select(
                lambda owner: tuple(
                    member for member in owner.players if member.alive and member.id != owner.id
                ),
                count=Exactly(1),
                prompt="仁德：选择获得手牌的其他角色",
                options_prompt="仁德：请选择一名其他角色",
                label=lambda member: member.name,
                key="recipient",
            )
        )
        if recipients is None:
            return
        recipient = recipients[0]
        if not self.alive or not recipient.alive:
            return
        await self.give_cards(
            recipient,
            selected.cards,
            message="仁德：将手牌交给一名其他角色",
        )
        after = before + len(selected.cards)
        await self.set_counter(_GIVEN_COUNTER, after)
        if before < 2 and after > 1 and self.alive and self.hp < self.max_hp:
            await self.recover(self, 1, message="仁德：回复1点体力")
