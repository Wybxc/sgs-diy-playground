"""陆逊：谦逊（目标禁止）与连营（失去最后手牌后的可选摸牌）。"""

from __future__ import annotations

from typing import Any

from sgs.contracts.ids import SkillId
from sgs.rules.domain import CARDS_MOVED, BoundPlayer, TargetQuery, TargetRuleOp
from sgs.rules.sdk import General, Skill, SkillTag

QIANXUN = SkillId("standard.qianxun")
LIANYING = SkillId("standard.lianying")


def _lost_last_hand_card(owner: BoundPlayer, event: Any) -> bool:
    payload = getattr(event, "payload", None)
    if not isinstance(payload, dict):
        return False
    moves = payload.get("moves")
    if not isinstance(moves, list):
        return False
    lost_hand = any(
        isinstance(move, dict)
        and move.get("from_kind") == "hand"
        and move.get("from_owner") == int(owner.id)
        for move in moves
    )
    return lost_hand and not owner.hand


_LIANYING_WINDOW = CARDS_MOVED.where(_lost_last_hand_card)


class LuXun(General):
    id = "standard.lu_xun"
    name = "陆逊"
    faction = "吴"
    gender = "male"
    max_health = 3

    qianxun_skill = Skill("谦逊", id=QIANXUN, tags=(SkillTag.LOCKED,))
    lianying_skill = Skill("连营", id=LIANYING)

    @qianxun_skill.target_rule(
        layer=0,
        priority=0,
        effect=TargetRuleOp.FORBID,
        reason="谦逊：你不是【顺手牵羊】和【乐不思蜀】的合法目标",
    )
    def qianxun(self: BoundPlayer, query: TargetQuery) -> bool:
        return bool(query.target.id == self.id and query.name in {"顺手牵羊", "乐不思蜀"})

    @lianying_skill.trigger(_LIANYING_WINDOW)
    async def lianying(self: BoundPlayer, event: Any) -> None:
        del event
        if not self.alive or not await self.invoke(
            "是否发动【连营】摸一张牌？",
            accept_label="发动【连营】",
            decline_label="不发动",
            key="activate",
        ):
            return
        await self.draw(1, message="连营：摸一张牌")
