"""标准/標刘备：仁德与激将主公技。

仁德：出牌阶段可将至少一张手牌交给一名其他存活角色，可重复发动；
此阶段内因本技能交出的手牌数首次跨过两张时回复 1 点体力。
激将：需要并非因回应激将/勤王而使用或打出【杀】时，令其他蜀势力角色
依次选择是否打出【杀】；提供牌仍归提供者，逻辑使用/打出归刘备。
"""

from __future__ import annotations

from sgs.contracts.ids import SkillId
from sgs.rules.domain import (
    BoundPlayer,
    CardOperation,
    CardRequest,
    Exactly,
    ResponsePurpose,
    select,
)
from sgs.rules.sdk import (
    CardZone,
    General,
    SelectedCards,
    SelectOwnCards,
    Skill,
    SkillTag,
)

LIU_BEI = "standard.liu_bei"
RENDE = SkillId("standard.rende")
JIJIANG = SkillId("standard.jijiang")
_SLASH_FACES = ("杀", "火杀", "雷杀")
_PHASE_COUNTER = "rende_phase"
_GIVEN_COUNTER = "rende_given"


def _can_rende(owner: BoundPlayer) -> bool:
    return bool(
        owner.is_play_phase()
        and owner.hand
        and any(member.alive and member.id != owner.id for member in owner.players)
    )


def _jijiang_targets(owner: BoundPlayer) -> tuple[BoundPlayer, ...]:
    return tuple(
        member
        for member in owner.players
        if member.alive
        and member.hp > 0
        and member.id != owner.id
        and owner.can_target("杀", member)
        and owner.in_attack_range(member)
    )


def _can_jijiang_use(owner: BoundPlayer) -> bool:
    if not owner.alive or owner.hp <= 0 or not owner.is_play_phase():
        return False
    if not any(
        member.alive and member.hp > 0 and member.id != owner.id and member.faction == "蜀"
        for member in owner.players
    ):
        return False
    limit = owner.use_limit("杀")
    if limit is not None and owner.used_in_phase(_SLASH_FACES) >= limit:
        return False
    return bool(_jijiang_targets(owner))


def _can_jijiang_assist(owner: BoundPlayer, helper: BoundPlayer, request: CardRequest) -> bool:
    del request
    return bool(
        owner.alive
        and owner.hp > 0
        and helper.alive
        and helper.hp > 0
        and helper.id != owner.id
        and helper.faction == "蜀"
    )


class LiuBei(General):
    id = LIU_BEI
    name = "刘备"
    faction = "蜀"
    gender = "male"
    max_health = 4

    rende_skill = Skill("仁德", id=RENDE)
    jijiang_skill = Skill("激将", id=JIJIANG, tags=(SkillTag.LORD,))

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
        # A move listener can take this grant away and even replace it.
        # Keep the accepted gift's recovery, never restore a lost counter.
        if self.holds_current_grant:
            await self.set_counter(_GIVEN_COUNTER, after)
        if before < 2 and after > 1 and self.alive and self.hp < self.max_hp:
            await self.recover(self, 1, message="仁德：回复1点体力")

    @jijiang_skill.active(
        offer="激将：令其他蜀势力角色打出一张【杀】作为你的【杀】使用",
        when=_can_jijiang_use,
        parameters=select(
            _jijiang_targets,
            count=Exactly(1),
            prompt="激将：选择此【杀】的目标",
            options_prompt="激将：请选择此【杀】的目标",
            label=lambda member: member.name,
            key="target",
        ),
    )
    async def jijiang_use(self: BoundPlayer, selected: tuple[BoundPlayer, ...]) -> None:
        if not self.alive or len(selected) != 1:
            return
        target = self.player(selected[0].id)
        if (
            not target.alive
            or target.hp <= 0
            or target.id == self.id
            or not self.is_play_phase()
            or not self.can_target("杀", target)
            or not self.in_attack_range(target)
        ):
            return
        committed = await self.request_assistance(
            CardRequest(
                player=self.id,
                names=frozenset(_SLASH_FACES),
                operation=CardOperation.USE,
                prompt="激将：令其他蜀势力角色打出一张【杀】",
                options_prompt="激将：请选择提供【杀】的蜀势力角色？",
                label_prefix="打出",
                reason="standard.jijiang/assist",
                commit_reason="standard.jijiang/assist-Slash",
                purpose=ResponsePurpose.SLASH_USE,
                use_target=target.id,
                beneficiary=self.id,
            )
        )
        if committed is None:
            return
        await self.complete_assisted_use(
            committed,
            targets=(target,),
            reason="standard.jijiang/use-Slash",
        )

    @jijiang_skill.response_assist(
        names=frozenset(_SLASH_FACES),
        operations=frozenset((CardOperation.USE, CardOperation.PLAY)),
        provider_operation=CardOperation.PLAY,
        reason="激将：其他蜀势力角色可打出一张【杀】",
    )
    def jijiang_assist(
        self: BoundPlayer,
        helper: BoundPlayer,
        request: CardRequest,
    ) -> bool:
        return _can_jijiang_assist(self, helper, request)
