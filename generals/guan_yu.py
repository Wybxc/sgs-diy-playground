"""关羽：武圣（表达式仅覆盖当前切片提供的牌区与时机）。"""

from __future__ import annotations

from collections.abc import Iterable

from sgs.contracts.ids import PlayerId, SkillId
from sgs.rules.domain import ViewContext, is_red
from sgs.rules.sdk import General, VirtualCard, view_as

WUSHENG = SkillId("standard.wusheng")


class GuanYu(General):
    id = "standard.guan_yu"
    name = "关羽"
    faction = "蜀"
    max_health = 4

    @view_as(WUSHENG, "武圣")
    def wusheng(
        self, view: ViewContext, player: PlayerId, instance: int, use: str
    ) -> Iterable[VirtualCard]:
        if use == "play":
            if not view.is_play_phase(player):
                return ()
        elif use != "respond":
            return ()
        proposed: list[VirtualCard] = []
        for card in view.hand(player):
            physical = view.card(card)
            if is_red(physical) and physical.name != "杀":
                proposed.append(
                    VirtualCard(
                        name="杀",
                        materials=(card,),
                        source_skill=WUSHENG,
                        source_instance=instance,
                        use=use,
                    )
                )
        return tuple(proposed)
