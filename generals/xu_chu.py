"""许褚：裸衣（摸牌阶段额定摸牌数-1，本回合杀或决斗伤害+1）。"""

from __future__ import annotations

from typing import Any

from sgs.contracts.ids import SkillId
from sgs.rules.domain import (
    DRAW_PHASE_BODY,
    PHASE_END,
    TURN_BEFORE_END,
    BoundPlayer,
    DamageQuery,
    DamageRuleModifier,
    RuleEffectUntil,
)
from sgs.rules.sdk import General, ModifierOp, ModifierSpec, Skill

LUOYI = SkillId("standard.luoyi")
_SLASH_OR_DUEL = frozenset({"杀", "火杀", "雷杀", "决斗"})


def _is_owner_draw_phase(owner: BoundPlayer, event: Any) -> bool:
    return bool(
        event.actor == owner.id and event.payload.get("phase") == "draw" and owner.draw_count > 0
    )


def _is_owner_slash_or_duel_damage(query: DamageQuery, owner_id: int) -> bool:
    return bool(
        query.source is not None
        and query.source.id == owner_id
        and query.card_name in _SLASH_OR_DUEL
    )


class XuChu(General):
    id = "standard.xu_chu"
    name = "许褚"
    faction = "魏"
    gender = "male"
    max_health = 4

    luoyi_skill = Skill("裸衣", id=LUOYI)

    @luoyi_skill.trigger(DRAW_PHASE_BODY.where(_is_owner_draw_phase))
    async def luoyi(self: BoundPlayer, event: Any) -> None:
        del event
        if not self.alive:
            return
        accepted = await self.invoke(
            "是否发动【裸衣】令额定摸牌数-1？若如此做，本回合你因【杀】或【决斗】造成的伤害+1",
            accept_label="发动【裸衣】",
            decline_label="不发动",
            key="activate",
        )
        if not accepted:
            return
        await self.apply_rule_effect(
            ModifierSpec(
                key="draw_count",
                layer=0,
                priority=0,
                op=ModifierOp.ADD,
                value=-1,
                reason="裸衣：摸牌阶段额定摸牌数-1",
            ),
            until=RuleEffectUntil(PHASE_END.timing, subject=self.id),
        )
        owner_id = int(self.id)
        await self.apply_rule_effect(
            DamageRuleModifier(
                delta=1,
                when=lambda query: _is_owner_slash_or_duel_damage(query, owner_id),
                layer=0,
                priority=0,
                reason="裸衣：本回合因【杀】或【决斗】造成的伤害+1",
            ),
            until=RuleEffectUntil(TURN_BEFORE_END.timing, subject=self.id),
        )
