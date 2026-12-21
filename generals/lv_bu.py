"""吕布：无双（锁定技修正与成为【决斗】目标后的即时规则效果）。"""

from __future__ import annotations

from typing import Any

from sgs.contracts.ids import CardUseId, SkillId
from sgs.rules.domain import (
    CARD_TARGET,
    CARD_USE_CLOSED_EVENT,
    BoundPlayer,
    RuleEffectUntil,
)
from sgs.rules.sdk import (
    General,
    ModifierOp,
    ModifierSpec,
    Skill,
    SkillTag,
    TriggerActivation,
)

WUSHUANG = SkillId("standard.wushuang")
_DUEL_TARGET_SLASH_COUNT_KEY = "duel_target_slash_count"


def _is_duel_target_after(self: BoundPlayer, event: Any) -> bool:
    payload = event.payload
    return bool(
        event.actor is not None
        and payload.get("name") == "决斗"
        and payload.get("target") == int(self.id)
        and isinstance(payload.get("card_use"), int)
    )


class LvBu(General):
    id = "standard.lv_bu"
    name = "吕布"
    faction = "群"
    gender = "male"
    max_health = 4

    wushuang_skill = Skill("无双", id=WUSHUANG, tags=(SkillTag.LOCKED,))

    @wushuang_skill.modifier()
    def wushuang() -> tuple[ModifierSpec, ...]:
        return (
            ModifierSpec(
                key="slash_evade_count",
                layer=0,
                priority=0,
                op=ModifierOp.SET,
                value=2,
                reason="无双：将抵消【杀】的方式改为依次使用两张【闪】",
            ),
            ModifierSpec(
                key="duel_slash_count",
                layer=0,
                priority=0,
                op=ModifierOp.SET,
                value=2,
                reason="无双：将【决斗】循环改为固定两张【杀】交换序列",
            ),
        )

    @wushuang_skill.trigger(
        CARD_TARGET.where(_is_duel_target_after),
        activation=TriggerActivation.MANDATORY,
    )
    async def wushuang_target(self: BoundPlayer, event: Any) -> None:
        use_id = CardUseId(int(event.payload["card_use"]))
        await self.apply_rule_effect(
            ModifierSpec(
                key=_DUEL_TARGET_SLASH_COUNT_KEY,
                layer=0,
                priority=0,
                op=ModifierOp.SET,
                value=2,
                reason="无双③：成为【决斗】目标后令对手须连续打出两张【杀】",
            ),
            target=self,
            correlation_use=use_id,
            until=RuleEffectUntil(CARD_USE_CLOSED_EVENT, card_use=use_id),
        )
