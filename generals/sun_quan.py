"""孙权：制衡（出牌阶段主动技）与主公技救援（吴角色用桃救援时回复+1）。"""

from __future__ import annotations

from sgs.contracts.ids import SkillId
from sgs.rules.domain import BoundPlayer, RecoveryQuery, ResponsePurpose
from sgs.rules.sdk import (
    CardZone,
    General,
    OncePerPhase,
    SelectedCards,
    SelectOwnCards,
    Skill,
    SkillTag,
)

ZHIHENG = SkillId("standard.zhiheng")
JIUYUAN = SkillId("standard.jiuyuan")


class SunQuan(General):
    id = "standard.sun_quan"
    name = "孙权"
    faction = "吴"
    gender = "male"
    max_health = 4

    zhiheng_skill = Skill("制衡", id=ZHIHENG)
    jiuyuan_skill = Skill("救援", id=JIUYUAN, tags=(SkillTag.LORD, SkillTag.LOCKED))

    @zhiheng_skill.active(
        offer="制衡：弃置任意张手牌或装备区牌，然后摸等量的牌",
        when=lambda self: self.is_play_phase(),
        parameters=SelectOwnCards(
            prompt="制衡：选择任意张手牌或装备区牌弃置，然后摸等量的牌",
            zones=frozenset({CardZone.HAND, CardZone.EQUIPMENT}),
            key="discard",
            options_prompt="制衡：请选择要弃置的牌",
        ),
        limit=OncePerPhase(),
    )
    async def zhiheng(self: BoundPlayer, selected: SelectedCards) -> None:
        # Selection is accepted, the limit is charged, and this handler was
        # entered by an explicit committed record. Only now pay the cost.
        await self.discard_selected(selected, message="制衡：弃置牌")
        count = len(selected.cards)
        await self.draw(count, message="制衡：摸牌")

    @jiuyuan_skill.recovery_rule(
        layer=0,
        priority=0,
        bonus=1,
        reason="救援：其他吴势力角色对你的【桃】回复体力+1",
    )
    def jiuyuan(self: BoundPlayer, query: RecoveryQuery) -> bool:
        return bool(
            self.alive
            and query.target.id == self.id
            and query.user.id != self.id
            and query.user_faction == "吴"
            and query.card_name == "桃"
            and query.purpose is ResponsePurpose.DYING_RESCUE
        )
