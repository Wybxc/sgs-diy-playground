"""关羽：武圣（表达式仅覆盖当前夹具的牌区与时机）。"""

from __future__ import annotations

from collections.abc import Iterable

from sgs.contracts.ids import PlayerId
from sgs.engine.state import GameState
from sgs.rules.fixture.cards import RED_SUITS
from sgs.rules.fixture.constants import PLAY_PHASE, STRIKE, WUSHENG
from sgs.rules.sdk import General, VirtualCard, view_as


class GuanYu(General):
    id = "standard.guan_yu"
    name = "关羽"
    faction = "蜀"
    max_health = 4

    @view_as(WUSHENG, "武圣")
    def wusheng(
        self, state: GameState, player: PlayerId, instance: int, use: str
    ) -> Iterable[VirtualCard]:
        if use == "play":
            if state.current_player != player or state.current_phase != PLAY_PHASE:
                return ()
        elif use != "respond":
            return ()
        proposed: list[VirtualCard] = []
        for card in state.hand(player):
            physical = state.cards[card]
            if physical.suit in RED_SUITS and physical.name != STRIKE:
                proposed.append(
                    VirtualCard(
                        name=STRIKE,
                        materials=(card,),
                        source_skill=WUSHENG,
                        source_instance=instance,
                        use=use,
                    )
                )
        return tuple(proposed)
