"""吕布：无双（每个目标条目的强制触发和独立效果）。"""

from __future__ import annotations

from typing import Any

from sgs.contracts.ids import CardEffectId, CardUseId, SkillId
from sgs.rules.domain import (
    CARD_TARGET,
    CARD_TARGET_SPECIFIED,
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
_SLASH = ModifierSpec("slash_evade_count", 0, 0, ModifierOp.SET, 2, "无双①：此目标需连续两次闪避")
_DUEL = ModifierSpec("duel_slash_count", 0, 0, ModifierOp.SET, 2, "无双②：决斗目标每轮须打出两张杀")
_DUEL_TARGET = ModifierSpec(
    "duel_target_slash_count", 0, 0, ModifierOp.SET, 2, "无双③：决斗使用者每轮须打出两张杀"
)


def _specified_slash(self: BoundPlayer, event: Any) -> bool:
    return event.actor == self.id and event.payload.get("name") in {"杀", "火杀", "雷杀"}


def _specified_duel(self: BoundPlayer, event: Any) -> bool:
    return event.actor == self.id and event.payload.get("name") == "决斗"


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

    @wushuang_skill.trigger(
        CARD_TARGET_SPECIFIED.where(_specified_slash),
        activation=TriggerActivation.MANDATORY,
        preview_modifier=_SLASH,
    )
    async def wushuang_slash(self: BoundPlayer, event: Any) -> None:
        use_id = CardUseId(event.payload["card_use"])
        await self.apply_rule_effect(
            _SLASH,
            target=self,
            correlation_effect=CardEffectId(event.payload["card_effect"]),
            until=RuleEffectUntil(CARD_USE_CLOSED_EVENT, card_use=use_id),
        )

    @wushuang_skill.trigger(
        CARD_TARGET_SPECIFIED.where(_specified_duel),
        activation=TriggerActivation.MANDATORY,
        preview_modifier=_DUEL,
    )
    async def wushuang_duel(self: BoundPlayer, event: Any) -> None:
        use_id = CardUseId(event.payload["card_use"])
        await self.apply_rule_effect(
            _DUEL,
            target=self,
            correlation_use=use_id,
            until=RuleEffectUntil(CARD_USE_CLOSED_EVENT, card_use=use_id),
        )

    @wushuang_skill.trigger(
        CARD_TARGET.where(_is_duel_target_after),
        activation=TriggerActivation.MANDATORY,
    )
    async def wushuang_target(self: BoundPlayer, event: Any) -> None:
        use_id = CardUseId(event.payload["card_use"])
        await self.apply_rule_effect(
            _DUEL_TARGET,
            target=self,
            correlation_use=use_id,
            until=RuleEffectUntil(CARD_USE_CLOSED_EVENT, card_use=use_id),
        )
