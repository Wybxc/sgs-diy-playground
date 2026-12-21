"""标准/標诸葛亮：观星与空城。

观星：准备阶段开始时，可将牌堆顶 X 张牌（X=min{存活角色数,5}）私有扣置
入处理区，再将任意数量按选择顺序置于牌堆顶，其余按选择顺序置于牌堆底。
空城为锁定技：没有手牌的拥有者不是【杀】和【决斗】的合法目标。
"""

from __future__ import annotations

from typing import Any

from sgs.contracts.ids import SkillId
from sgs.rules.domain import (
    PHASE_START,
    AtMost,
    BoundPlayer,
    Exactly,
    TargetQuery,
    TargetRuleOp,
    select_cards,
)
from sgs.rules.sdk import General, Skill, SkillTag

GUANXING = SkillId("standard.guanxing")
KONGCHENG = SkillId("standard.kongcheng")


def _is_owner_prepare_phase(owner: BoundPlayer, event: Any) -> bool:
    return bool(
        event.actor == owner.id
        and isinstance(event.payload, dict)
        and event.payload.get("phase") == "prepare"
    )


class ZhugeLiang(General):
    id = "standard.zhuge_liang"
    name = "诸葛亮"
    faction = "蜀"
    gender = "male"
    max_health = 3

    guanxing_skill = Skill("观星", id=GUANXING)
    kongcheng_skill = Skill("空城", id=KONGCHENG, tags=(SkillTag.LOCKED,))

    @guanxing_skill.trigger(PHASE_START.where(_is_owner_prepare_phase))
    async def guanxing(self: BoundPlayer, event: Any) -> None:
        del event
        if not self.alive:
            return
        if not await self.invoke(
            "是否发动【观星】？",
            accept_label="发动【观星】",
            decline_label="不发动",
            key="activate",
        ):
            return
        if not self.alive:
            return
        count = min(sum(1 for member in self.players if member.alive), 5)
        viewed = await self.view_deck_top(
            count,
            message="观星：将牌堆顶的牌扣置入处理区",
        )
        selected_top = await self.select(
            select_cards(
                viewed,
                count=AtMost(len(viewed)),
                prompt="观星：选择任意数量置于牌堆顶的牌（其余置于牌堆底）",
                options_prompt="选择置于牌堆顶的牌",
                key="top",
            )
        )
        top = () if selected_top is None else selected_top
        chosen = set(top)
        remaining = tuple(card for card in viewed if card not in chosen)
        if len(remaining) > 1:
            selected_bottom = await self.select(
                select_cards(
                    remaining,
                    count=Exactly(len(remaining)),
                    prompt="观星：决定其余牌在牌堆底的放置顺序",
                    options_prompt="按牌堆底自上而下的顺序选择全部剩余牌",
                    key="bottom",
                )
            )
            bottom = () if selected_bottom is None else selected_bottom
        else:
            bottom = remaining
        await self.place_viewed_cards(
            top=top,
            bottom=bottom,
            message="观星：将牌置于牌堆顶与牌堆底",
        )

    @kongcheng_skill.target_rule(
        layer=0,
        priority=0,
        effect=TargetRuleOp.FORBID,
        reason="空城：没有手牌时不是【杀】或【决斗】的合法目标",
    )
    def kongcheng(self: BoundPlayer, query: TargetQuery) -> bool:
        return bool(
            query.target.id == self.id
            and query.target.hand_count == 0
            and query.name in {"杀", "火杀", "雷杀", "决斗"}
        )
