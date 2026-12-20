"""赵云：龙胆（视为牌转化：出牌阶段【闪】当【杀】，响应阶段双向转换）。"""

from __future__ import annotations

from collections.abc import Iterable

from sgs.contracts.ids import SkillId
from sgs.rules.domain import BoundPlayer
from sgs.rules.sdk import General, Skill, VirtualCard

LONGDAN = SkillId("standard.longdan")
SLASH_FACES = ("杀", "火杀", "雷杀")


class ZhaoYun(General):
    id = "standard.zhao_yun"
    name = "赵云"
    faction = "蜀"
    gender = "male"
    max_health = 4

    longdan_skill = Skill("龙胆", id=LONGDAN)

    @longdan_skill.view_as()
    def longdan(self: BoundPlayer, use: str) -> Iterable[VirtualCard]:
        context = self.view_as_context
        proposed: list[VirtualCard] = []
        if use == "play":
            if not (self.is_play_phase() or (context is not None and context.forced)):
                return ()
            for card in (*self.hand, *self.equipment):
                if self.card(card).name == "闪":
                    proposed.append(VirtualCard(name="杀", materials=(card,), use=use))
        elif use == "respond":
            for card in (*self.hand, *self.equipment):
                name = self.card(card).name
                if name in SLASH_FACES:
                    proposed.append(VirtualCard(name="闪", materials=(card,), use=use))
                elif name == "闪":
                    proposed.append(VirtualCard(name="杀", materials=(card,), use=use))
        return tuple(proposed)
