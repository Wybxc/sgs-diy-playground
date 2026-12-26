"""甘宁：奇袭（将一张黑色牌当【过河拆桥】使用）。"""

from __future__ import annotations

from collections.abc import Iterable

from sgs.contracts.ids import SkillId
from sgs.rules.domain import BoundPlayer, is_black
from sgs.rules.sdk import General, Skill, VirtualCard

QIXI = SkillId("standard.qixi")


class GanNing(General):
    id = "standard.gan_ning"
    name = "甘宁"
    faction = "吴"
    gender = "male"
    max_health = 4

    qixi_skill = Skill("奇袭", id=QIXI)

    @qixi_skill.view_as(material_count=1)
    def qixi(self: BoundPlayer, use: str) -> Iterable[VirtualCard]:
        if use != "play":
            return ()
        context = self.view_as_context
        if not (self.is_play_phase() or (context is not None and context.forced)):
            return ()
        proposed: list[VirtualCard] = []
        for card in self.view_as_cards:
            physical = self.card(card)
            if is_black(physical) and physical.name != "过河拆桥":
                proposed.append(
                    VirtualCard(
                        name="过河拆桥",
                        materials=(card,),
                        use=use,
                    )
                )
        return tuple(proposed)
