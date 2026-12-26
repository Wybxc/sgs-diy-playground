"""张辽：突袭（摸牌阶段开始令额定摸牌归零并获得至多两名角色各一张手牌）。"""

from __future__ import annotations

from typing import Any

from sgs.contracts.ids import SkillId
from sgs.rules.domain import (
    DRAW_PHASE_START_SECOND,
    PHASE_END,
    Between,
    BoundPlayer,
    RuleEffectUntil,
    select,
)
from sgs.rules.sdk import General, ModifierOp, ModifierSpec, Skill

TU_XI = SkillId("standard.tuxi")
_DRAW_COUNT_KEY = "draw_count"


def _action_order(owner: BoundPlayer) -> tuple[BoundPlayer, ...]:
    players = owner.players
    start = next(index for index, member in enumerate(players) if member.id == owner.id)
    return (*players[start:], *players[:start])


def _tuxi_candidates(owner: BoundPlayer) -> tuple[BoundPlayer, ...]:
    return tuple(
        member
        for member in _action_order(owner)
        if member.alive and member.id != owner.id and member.hand
    )


def _can_tuxi(owner: BoundPlayer, event: Any) -> bool:
    payload = getattr(event, "payload", None)
    return bool(
        owner.alive
        and event.actor == owner.id
        and isinstance(payload, dict)
        and payload.get("phase") == "draw"
        and owner.draw_count > 0
        and _tuxi_candidates(owner)
    )


class ZhangLiao(General):
    id = "standard.zhang_liao"
    name = "张辽"
    faction = "魏"
    gender = "male"
    max_health = 4

    tuxi_skill = Skill("突袭", id=TU_XI)

    @tuxi_skill.trigger(DRAW_PHASE_START_SECOND.where(_can_tuxi))
    async def tuxi(self: BoundPlayer, event: Any) -> None:
        del event
        if not await self.invoke(
            "是否发动【突袭】，令额定摸牌数改为0并获得至多两名角色各一张手牌？",
            accept_label="发动【突袭】",
            decline_label="不发动",
            key="activate",
        ):
            return
        await self.apply_rule_effect(
            ModifierSpec(
                key=_DRAW_COUNT_KEY,
                layer=0,
                priority=0,
                op=ModifierOp.SET,
                value=0,
                reason="突袭：额定摸牌数改为0",
            ),
            until=RuleEffectUntil(PHASE_END.timing, subject=self.id),
        )
        candidates = _tuxi_candidates(self)
        if not candidates:
            return
        selected = await self.select(
            select(
                lambda owner: _tuxi_candidates(owner),
                count=Between(1, 2),
                prompt="突袭：选择至多两名有手牌的其他角色",
                options_prompt="突袭：请选择要获得手牌的角色",
                label=lambda member: member.name,
                key="targets",
            )
        )
        if selected is None:
            return
        chosen_ids = {member.id for member in selected}
        for target in _action_order(self):
            if target.id not in chosen_ids:
                continue
            if not self.alive:
                return
            if not target.alive or not target.hand:
                continue
            card = await self.select_hidden_hand_card(
                target,
                prompt=f"突袭：选择{target.name}的一张手牌",
                key=f"card_{int(target.id)}",
            )
            if not self.alive or not target.alive or card not in target.hand:
                continue
            await self.obtain_hand_card(
                card,
                from_player=target,
                message=f"突袭：获得{target.name}的一张手牌",
            )
