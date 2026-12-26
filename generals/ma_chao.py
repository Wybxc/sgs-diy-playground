"""马超：马术（锁定距离修正）与铁骑（杀指定目标后的判定响应禁止）。"""

from __future__ import annotations

from typing import Any

from sgs.contracts.ids import CardEffectId, CardUseId, PlayerId, SkillId
from sgs.rules.domain import (
    CARD_TARGET_SPECIFIED,
    CARD_USE_CLOSED_EVENT,
    SLASH_TARGET_EFFECT_SETTLED,
    BoundPlayer,
    ResponsePurpose,
    ResponseRuleModifier,
    ResponseRuleOp,
    RuleEffectUntil,
    is_red,
)
from sgs.rules.sdk import General, ModifierOp, ModifierSpec, Skill, SkillTag

MASHU = SkillId("standard.mashu")
TIEJI = SkillId("standard.tieji")
_DISTANCE_KEY = "distance"
_SLASH_NAMES = frozenset({"杀", "火杀", "雷杀"})


def _is_owner_slash_target(owner: BoundPlayer, event: Any) -> bool:
    payload = getattr(event, "payload", None)
    if not isinstance(payload, dict):
        return False
    if payload.get("user") != int(owner.id) or payload.get("name") not in _SLASH_NAMES:
        return False
    target = payload.get("target")
    if isinstance(target, bool) or not isinstance(target, int):
        return False
    return bool(owner.alive and owner.player(PlayerId(target)).alive)


class MaChao(General):
    id = "standard.ma_chao"
    name = "马超"
    faction = "蜀"
    gender = "male"
    max_health = 4

    mashu_skill = Skill("马术", id=MASHU, tags=(SkillTag.LOCKED,))
    tieji_skill = Skill("铁骑", id=TIEJI)

    @mashu_skill.modifier()
    def mashu() -> ModifierSpec:
        return ModifierSpec(
            key=_DISTANCE_KEY,
            layer=0,
            priority=0,
            op=ModifierOp.ADD,
            value=-1,
            reason="马术：你至其他角色的距离-1",
        )

    @tieji_skill.trigger(CARD_TARGET_SPECIFIED.where(_is_owner_slash_target))
    async def tieji(self: BoundPlayer, event: Any) -> None:
        payload = event.payload
        target_id = PlayerId(int(payload["target"]))
        use_id = CardUseId(int(payload["card_use"]))
        effect_id = CardEffectId(int(payload["card_effect"]))
        if not await self.invoke(
            "是否发动【铁骑】进行判定？",
            accept_label="发动【铁骑】",
            decline_label="不发动",
            key="activate",
        ):
            return
        judgment = await self.judge(reason="铁骑")
        if not is_red(judgment) or not self.alive:
            return
        target = self.player(target_id)
        if not target.alive:
            return
        owner_id = self.id
        await self.apply_rule_effect(
            ResponseRuleModifier(
                op=ResponseRuleOp.FORBID,
                when=lambda query: (
                    query.purpose is ResponsePurpose.EVADE
                    and query.source is not None
                    and query.source.id == owner_id
                    and query.responder.id == target_id
                    and query.card_use == use_id
                    and "闪" in query.names
                ),
                layer=0,
                priority=0,
                reason="铁骑：此【杀】对此目标结算中不可使用【闪】",
            ),
            target=target,
            correlation_effect=effect_id,
            until=(
                RuleEffectUntil(
                    SLASH_TARGET_EFFECT_SETTLED,
                    subject=target_id,
                    card_use=use_id,
                    card_effect=effect_id,
                ),
                RuleEffectUntil(CARD_USE_CLOSED_EVENT, card_use=use_id),
            ),
        )
