"""甄姬：倾国（响应阶段将黑色手牌视为【闪】打出；洛神未实现）。"""

from __future__ import annotations

from collections.abc import Iterable

from sgs.contracts.ids import SkillId
from sgs.rules.domain import BoundPlayer, is_red
from sgs.rules.sdk import General, Skill, VirtualCard

QINGGUO = SkillId("standard.qingguo")


class ZhenJi(General):
    id = "standard.zhen_ji"
    name = "甄姬"
    faction = "魏"
    gender = "female"
    max_health = 3

    qingguo_skill = Skill("倾国", id=QINGGUO)

    @qingguo_skill.view_as()
    def qingguo(self: BoundPlayer, use: str) -> Iterable[VirtualCard]:
        context = self.view_as_context
        if use == "respond":
            pass
        elif use == "play":
            if context is None or not context.requested:
                return ()
        else:
            return ()
        proposed: list[VirtualCard] = []
        for card in self.hand:
            physical = self.card(card)
            if not is_red(physical) and physical.name != "闪":
                proposed.append(VirtualCard(name="闪", materials=(card,), use=use))
        return tuple(proposed)
