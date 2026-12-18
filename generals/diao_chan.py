"""貂蝉：闭月（结束阶段开始时可摸一张牌；离间未实现）。"""

from __future__ import annotations

from typing import Any

from sgs.contracts.ids import SkillId
from sgs.rules.domain import PHASE_START, BoundPlayer
from sgs.rules.sdk import General, Skill

BIYUE = SkillId("standard.biyue")

_BIYUE_TRIGGER = PHASE_START.where(
    lambda self, event: bool(event.actor == self.id and event.payload.get("phase") == "end")
)


class DiaoChan(General):
    id = "standard.diao_chan"
    name = "貂蝉"
    faction = "群"
    gender = "female"
    max_health = 3

    biyue_skill = Skill("闭月", id=BIYUE)

    @biyue_skill.trigger(_BIYUE_TRIGGER)
    async def biyue(self: BoundPlayer, event: Any) -> None:
        del event
        if not self.alive:
            return
        accepted = await self.invoke(
            "是否发动【闭月】摸一张牌？",
            accept_label="发动【闭月】",
            decline_label="不发动",
            key="activate",
        )
        if not accepted:
            return
        await self.draw(1, message="闭月：摸一张牌")
        await self.record_use(summary="闭月：摸一张牌", details={"drawn": 1})
