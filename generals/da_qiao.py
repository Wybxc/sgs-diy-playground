"""标准/標大乔：国色与流离。

国色在声明使用【乐不思蜀】时把实体牌选择标准改为自己的一张方块牌。
流离在拥有者成为【杀】的目标时，可弃置一张牌并把此【杀】转移给自己
攻击范围内的一名合法目标；距离关系限制不参与该次目标合法性检测，但
新目标仍须满足共享目标限制并位于流离拥有者的攻击范围内。
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sgs.contracts.ids import CardUseId, SkillId
from sgs.rules.domain import (
    CARD_TARGET_BECOMING,
    BoundPlayer,
    Exactly,
    select,
    select_cards,
)
from sgs.rules.sdk import General, Skill, VirtualCard

GUOSE = SkillId("standard.guose")
LIULI = SkillId("standard.liuli")
_SLASH_NAMES = frozenset({"杀", "火杀", "雷杀"})


def _is_owner_slash_target(owner: BoundPlayer, event: Any) -> bool:
    payload = getattr(event, "payload", None)
    return bool(
        owner.alive
        and isinstance(payload, dict)
        and payload.get("target") == int(owner.id)
        and payload.get("name") in _SLASH_NAMES
    )


class DaQiao(General):
    id = "standard.da_qiao"
    name = "大乔"
    faction = "吴"
    gender = "female"
    max_health = 3

    guose_skill = Skill("国色", id=GUOSE)
    liuli_skill = Skill("流离", id=LIULI)

    @guose_skill.view_as(material_count=1)
    def guose(self: BoundPlayer, use: str) -> Iterable[VirtualCard]:
        if use != "play":
            return ()
        context = self.view_as_context
        if not (self.is_play_phase() or (context is not None and context.forced)):
            return ()
        proposed: list[VirtualCard] = []
        for card in self.view_as_cards:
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

    @liuli_skill.trigger(CARD_TARGET_BECOMING.where(_is_owner_slash_target))
    async def liuli(self: BoundPlayer, event: Any) -> None:
        payload = event.payload
        card_use = CardUseId(int(payload["card_use"]))
        if not self.alive or not (self.hand or self.equipment):
            return
        if not self.legal_retarget_candidates(card_use, within_attack_range=True):
            return
        if not await self.invoke(
            "是否发动【流离】，弃置一张牌并将此【杀】转移给另一名角色？",
            accept_label="发动流离",
            decline_label="不发动",
            key="activate",
        ):
            return
        chosen_target = await self.select(
            select(
                lambda owner: owner.legal_retarget_candidates(
                    card_use,
                    within_attack_range=True,
                ),
                count=Exactly(1),
                prompt="流离：选择你攻击范围内此【杀】的合法目标",
                options_prompt="流离：选择要转移到的角色",
                label=lambda candidate: candidate.name,
                key="target",
            )
        )
        assert chosen_target is not None
        replacement = chosen_target[0]
        chosen_discard = await self.select(
            select_cards(
                lambda owner: (*owner.hand, *owner.equipment),
                count=Exactly(1),
                prompt="流离：选择一张牌弃置",
                options_prompt="流离：选择要弃置的牌",
                key="discard",
            )
        )
        assert chosen_discard is not None
        await self.transfer_card_target(
            card_use,
            replacement,
            discard=chosen_discard[0],
            within_attack_range=True,
            message="流离：弃置一张牌并转移此【杀】",
        )
