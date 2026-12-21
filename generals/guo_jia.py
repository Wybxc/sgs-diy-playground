"""标准/標郭嘉：天妒与遗计。

天妒：当拥有者的判定结果确定后，可选择获得本次判定牌。
遗计：当拥有者受到 1 点伤害后，可将牌堆顶两张牌私有扣置入处理区，再按
规则选择分配方式交给角色；两点伤害在同一伤害事件中提供两次机会。
"""

from __future__ import annotations

from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.rules.domain import (
    DAMAGE_AFTER,
    JUDGMENT_RESULT,
    BoundPlayer,
    Damage,
    Exactly,
    Judgment,
    PublicSourceZone,
    describe,
    select,
)
from sgs.rules.sdk import General, Skill

TIANDU = SkillId("standard.tiandu")
YIJI = SkillId("standard.yiji")

_YIJI_TRIGGER = DAMAGE_AFTER.where(lambda self, event: event.target == self.id).up_to(
    lambda self, event: event.amount
)


class GuoJia(General):
    id = "standard.guo_jia"
    name = "郭嘉"
    faction = "魏"
    gender = "male"
    max_health = 3

    tiandu_skill = Skill("天妒", id=TIANDU)
    yiji_skill = Skill("遗计", id=YIJI)

    @tiandu_skill.trigger(JUDGMENT_RESULT.where(lambda self, event: event.player == self.id))
    async def tiandu(self: BoundPlayer, event: Judgment) -> None:
        if not self.alive:
            return
        accepted = await self.invoke(
            "是否发动【天妒】获得本次判定牌？",
            accept_label="发动【天妒】",
            decline_label="不发动",
            key="activate",
        )
        if not accepted:
            return
        if not self.alive:
            return
        await self.obtain_card(
            event.card,
            from_zone=PublicSourceZone.PROCESSING,
            message="天妒：获得本次判定牌",
        )

    @yiji_skill.trigger(_YIJI_TRIGGER)
    async def yiji(self: BoundPlayer, event: Damage) -> None:
        if not self.alive:
            return
        if not await self.invoke(
            "是否发动【遗计】？",
            accept_label="发动【遗计】",
            decline_label="不发动",
            key="activate",
        ):
            return
        if not self.alive:
            return
        cards = await self.view_deck_top(2, message="遗计：将牌堆顶两张牌扣置入处理区")
        first, second = cards
        living = tuple((member.id, member.name) for member in self.players if member.alive)
        first_face = describe(self.card(first))
        second_face = describe(self.card(second))
        plans: dict[tuple[tuple[CardId, PlayerId], ...], str] = {}
        for recipient, name in living:
            plans.setdefault(
                ((first, recipient), (second, recipient)),
                f"将{first_face}和{second_face}交给{name}",
            )
        for assigned, other, assigned_face, other_face in (
            (first, second, first_face, second_face),
            (second, first, second_face, first_face),
        ):
            for other_recipient, other_name in living:
                if other_recipient == self.id:
                    continue
                for second_recipient, second_name in living:
                    if second_recipient == other_recipient:
                        continue
                    plans.setdefault(
                        ((assigned, other_recipient), (other, second_recipient)),
                        f"将{assigned_face}交给{other_name}，将{other_face}交给{second_name}",
                    )
        selected = await self.select(
            select(
                tuple(plans),
                count=Exactly(1),
                prompt="遗计：选择牌堆顶两张牌的分配方式",
                options_prompt="选择遗计分配方式",
                label=lambda plan: plans[plan],
                key="distribute",
            )
        )
        if selected is None:  # pragma: no cover - Exactly(1) cannot cancel
            return
        assignments = selected[0]
        await self.give_viewed_cards(
            tuple((card, self.player(recipient)) for card, recipient in assignments),
            message="遗计：将观看牌交给角色",
        )
