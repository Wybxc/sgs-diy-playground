"""关羽：武圣（绑定角色只读视图；表达式仅覆盖当前切片的牌区与时机）。"""

from __future__ import annotations

from collections.abc import Iterable

from sgs.contracts.ids import SkillId
from sgs.rules.domain import BoundPlayer, is_red
from sgs.rules.sdk import General, Skill, VirtualCard

WUSHENG = SkillId("standard.wusheng")


class GuanYu(General):
    id = "standard.guan_yu"
    name = "关羽"
    faction = "蜀"
    gender = "male"
    max_health = 4

    wusheng_skill = Skill("武圣", id=WUSHENG)

    @wusheng_skill.view_as(material_count=1)
    def wusheng(self: BoundPlayer, use: str) -> Iterable[VirtualCard]:
        context = self.view_as_context
        if use == "play":
            if not (self.is_play_phase() or (context is not None and context.forced)):
                return ()
        elif use != "respond":
            return ()
        proposed: list[VirtualCard] = []
        for card in self.view_as_cards:
            physical = self.card(card)
            if is_red(physical) and physical.name != "杀":
                proposed.append(VirtualCard(name="杀", materials=(card,), use=use))
        return tuple(proposed)
