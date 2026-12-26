"""甄姬：倾国（黑色手牌视为【闪】）与洛神（准备阶段判定并获得黑色判定牌）。"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sgs.contracts.ids import SkillId
from sgs.rules.domain import (
    PHASE_START,
    BoundPlayer,
    PublicSourceZone,
    Suit,
    is_red,
)
from sgs.rules.sdk import General, Skill, VirtualCard

QINGGUO = SkillId("standard.qingguo")
LUOSHEN = SkillId("standard.luoshen")


def _is_owner_prepare_phase(owner: BoundPlayer, event: Any) -> bool:
    return bool(
        event.actor == owner.id
        and isinstance(event.payload, dict)
        and event.payload.get("phase") == "prepare"
    )


class ZhenJi(General):
    id = "standard.zhen_ji"
    name = "甄姬"
    faction = "魏"
    gender = "female"
    max_health = 3

    qingguo_skill = Skill("倾国", id=QINGGUO)
    luoshen_skill = Skill("洛神", id=LUOSHEN)

    @qingguo_skill.view_as(material_count=1)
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
        for card in self.view_as_hand:
            physical = self.card(card)
            if not is_red(physical) and physical.name != "闪":
                proposed.append(VirtualCard(name="闪", materials=(card,), use=use))
        return tuple(proposed)

    @luoshen_skill.trigger(PHASE_START.where(_is_owner_prepare_phase))
    async def luoshen(self: BoundPlayer, event: Any) -> None:
        del event
        if not self.alive:
            return
        if not await self.invoke(
            "是否发动【洛神】进行判定？",
            accept_label="发动【洛神】",
            decline_label="不发动",
            key="activate",
        ):
            return
        while self.alive:
            card = await self.judge(reason="洛神", discard_result=False)
            if not self.alive:
                await self.discard_processing_card(card.id, message="洛神：判定牌进入弃牌堆")
                return
            if card.suit in {Suit.SPADE.value, Suit.CLUB.value}:
                await self.obtain_card(
                    card.id,
                    from_zone=PublicSourceZone.PROCESSING,
                    message="洛神：获得黑色判定牌",
                )
                if not self.alive:
                    return
                if not await self.confirm(
                    "是否继续发动【洛神】进行判定？",
                    accept_label="继续判定",
                    decline_label="结束洛神",
                    key="repeat",
                ):
                    return
            else:
                await self.discard_processing_card(card.id, message="洛神：红色判定牌进入弃牌堆")
                return
