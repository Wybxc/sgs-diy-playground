"""华佗：急救（回合外将红色手牌视为【桃】使用；青囊未实现）。"""

from __future__ import annotations

from collections.abc import Iterable

from sgs.contracts.ids import SkillId
from sgs.rules.domain import BoundPlayer, is_red
from sgs.rules.sdk import General, Skill, VirtualCard

JIJIU = SkillId("standard.jijiu")


class HuaTuo(General):
    id = "standard.hua_tuo"
    name = "华佗"
    faction = "群"
    gender = "male"
    max_health = 3

    jijiu_skill = Skill("急救", id=JIJIU)

    @jijiu_skill.view_as()
    def jijiu(self: BoundPlayer, use: str) -> Iterable[VirtualCard]:
        if use != "play" or self.is_current_player():
            return ()
        proposed: list[VirtualCard] = []
        for card in self.hand:
            physical = self.card(card)
            if is_red(physical) and physical.name != "桃":
                proposed.append(VirtualCard(name="桃", materials=(card,), use=use))
        return tuple(proposed)
