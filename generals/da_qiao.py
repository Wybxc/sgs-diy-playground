"""标准/標大乔：国色（已实现）与流离（尚未实现，部分参考类）。

国色：当声明使用【乐不思蜀】时，可将对应实体牌改为自己的一张方块牌。
标准/標流离的目标转移机制尚未实现，因此本类当前只声明国色，不冒充完整
标准/標大乔。
"""

from __future__ import annotations

from collections.abc import Iterable

from sgs.contracts.ids import SkillId
from sgs.rules.domain import BoundPlayer
from sgs.rules.sdk import General, Skill, VirtualCard

GUOSE = SkillId("standard.guose")


class DaQiao(General):
    id = "standard.da_qiao"
    name = "大乔"
    faction = "吴"
    gender = "female"
    max_health = 3

    guose_skill = Skill("国色", id=GUOSE)

    @guose_skill.view_as()
    def guose(self: BoundPlayer, use: str) -> Iterable[VirtualCard]:
        if use != "play":
            return ()
        context = self.view_as_context
        if not (self.is_play_phase() or (context is not None and context.forced)):
            return ()
        proposed: list[VirtualCard] = []
        for card in (*self.hand, *self.equipment):
            physical = self.card(card)
            if physical.suit == "diamond" and physical.name != "乐不思蜀":
                proposed.append(
                    VirtualCard(
                        name="乐不思蜀",
                        materials=(card,),
                        use=use,
                    )
                )
        return proposed
