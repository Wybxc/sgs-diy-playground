"""User-authored DIY draft snapshot: 董卓（群，4/4，董卓霸京师）.

Source: user-provided Notion design snapshot, read 2026-12-19 17:45 UTC and
recorded in ``docs/references/user-diy-designs.md``. This module implements
all four authored clauses as a development snapshot; it is not formal rule
coverage or an admitted content package.

Implemented from the snapshot:

* 〖暴袭〗: once per turn, after any character becomes a living target of a
  committed black physical card, the owner may discard one own hand/equipment
  card, deal 1 damage to that target, then increase maximum health by 1.
* 〖入京〗: mandatory once-per-game awakening at the owner's prepare phase
  while the owner's maximum health is uniquely highest among living roles;
  draw up to maximum health, lose 〖暴袭〗, and gain 〖崩坏〗 and 〖僭极〗.
* 〖崩坏〗: mandatory end-phase activation followed by a real choice to lose
  one health or reduce maximum health by one.
* 〖僭极〗: roles whose maximum health is not greater than the owner's cannot
  respond to cards the owner uses; after the owner's health or maximum health
  actually changes, the owner draws one card per atomic change operation.

Interpretation boundary:

* The selected user text does not separately spell out simultaneous
  health-and-maximum adjustments. This implementation treats one atomic
  maximum-health change that also clamps current health as one change event
  and one draw; that interpretation is recorded as a draft verification case.
* Reducing maximum health to zero clamps current health to zero and enters
  the shared unrescuable direct-death path rather than a dying rescue window
  (`bahamut-2018.3-16 sn=118 L`), so 〖崩坏〗 remains selectable even at 1/1.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from sgs.contracts.ids import PlayerId, SkillId
from sgs.rules.authoring import (
    CARD_TARGET,
    HEALTH_CHANGED,
    PHASE_END,
    PHASE_START,
    BoundPlayer,
    Exactly,
    General,
    HealthChange,
    OncePerGame,
    OncePerTurn,
    ResponseQuery,
    ResponseRuleOp,
    Skill,
    SkillTag,
    TriggerActivation,
    option,
    select_cards,
)
from sgs.rules.sdk import ExtensionPackage

BAO_XI = SkillId("diy.user_design.dong_zhuo.bao_xi")
RU_JING = SkillId("diy.user_design.dong_zhuo.ru_jing")
BENG_HUAI = SkillId("diy.user_design.dong_zhuo.beng_huai")
JIAN_JI = SkillId("diy.user_design.dong_zhuo.jian_ji")


def _is_unique_highest_max_health(owner: BoundPlayer) -> bool:
    return bool(owner.alive) and all(
        member.max_hp < owner.max_hp
        for member in owner.players
        if member.id != owner.id and member.alive
    )


def _prepare_phase_of_owner(owner: BoundPlayer, event: Any) -> bool:
    payload = getattr(event, "payload", {})
    return bool(
        _is_unique_highest_max_health(owner)
        and isinstance(payload, dict)
        and payload.get("phase") == "prepare"
        and payload.get("player") == int(owner.id)
    )


def _end_phase_of_owner(owner: BoundPlayer, event: Any) -> bool:
    payload = getattr(event, "payload", {})
    return bool(
        owner.alive
        and isinstance(payload, dict)
        and payload.get("phase") == "end"
        and payload.get("player") == int(owner.id)
    )


def _can_raid(owner: BoundPlayer, event: Any) -> bool:
    payload = getattr(event, "payload", {})
    target_alive = False
    if isinstance(payload, dict) and isinstance(payload.get("target"), int):
        target_alive = owner.player(PlayerId(payload["target"])).alive
    return bool(
        owner.alive
        and isinstance(payload, dict)
        and payload.get("black") is True
        and (owner.hand or owner.equipment)
        and target_alive
    )


def _owner_health_changed(owner: BoundPlayer, event: HealthChange) -> bool:
    return bool(event.target == owner.id and (event.health_changed or event.max_health_changed))


class DongZhuo(General):
    id = "diy.user_design.dong_zhuo"
    name = "董卓"
    faction = "群"
    max_health = 4

    bao_xi = Skill(
        "暴袭",
        id=BAO_XI,
        description="用户设计草案：黑色牌目标后弃一张牌造成伤害并加上限。",
    )
    ru_jing = Skill(
        "入京",
        id=RU_JING,
        description="用户设计草案（部分实现）：唯一最高体力上限时觉醒并替换技能。",
        tags=(SkillTag.AWAKENING,),
    )
    beng_huai = Skill(
        "崩坏",
        id=BENG_HUAI,
        description="用户设计草案：结束阶段选择失去1点体力或减1点体力上限。",
        tags=(SkillTag.LOCKED,),
    )
    jian_ji = Skill(
        "僭极",
        id=JIAN_JI,
        description=(
            "用户设计草案：体力上限不超过你的角色不可响应你使用的牌；"
            "你的体力值或体力上限变化后摸一张牌。"
        ),
        tags=(SkillTag.LOCKED,),
    )

    @bao_xi.trigger(CARD_TARGET.where(_can_raid), limit=OncePerTurn())
    async def raid(self: BoundPlayer, event: Any) -> None:
        if not _can_raid(self, event):
            return
        payload = event.payload
        target_id = PlayerId(int(payload["target"]))
        target = self.player(target_id)
        if not await self.invoke(
            f"是否发动【暴袭】，弃置一张牌并对{target.name}造成1点伤害？",
            accept_label="发动【暴袭】",
            decline_label="不发动",
            key="activate",
        ):
            return
        chosen = await self.select(
            select_cards(
                lambda owner: (*owner.hand, *owner.equipment),
                count=Exactly(1),
                prompt="暴袭：弃置一张牌",
                options_prompt="暴袭：请选择要弃置的牌",
                key="discard",
            )
        )
        assert chosen is not None
        await self.discard_cards(chosen[0], message="暴袭：弃置一张牌")
        await self.damage(target, 1)
        if not self.alive:
            return
        await self.change_max_health(1, message="暴袭：加1点体力上限")

    @ru_jing.trigger(
        PHASE_START.where(_prepare_phase_of_owner),
        activation=TriggerActivation.MANDATORY,
        limit=OncePerGame(),
    )
    async def awaken(self: BoundPlayer, event: Any) -> None:
        del event
        before_hand = len(self.hand)
        needed = max(0, self.max_hp - before_hand)
        if needed > 0:
            await self.draw(needed, message="入京：将手牌摸至体力上限")
        had_bao_xi = self.has_skill(BAO_XI)
        if had_bao_xi:
            await self.revoke_skill(BAO_XI, message="入京：失去暴袭")
        await self.grant_skill(BENG_HUAI)
        await self.grant_skill(JIAN_JI)

    @beng_huai.trigger(
        PHASE_END.where(_end_phase_of_owner),
        activation=TriggerActivation.MANDATORY,
    )
    async def collapse(self: BoundPlayer, event: Any) -> None:
        del event
        if not self.alive:
            return
        await self.choose_one(
            "崩坏：选择一项",
            option(
                "失去1点体力",
                self.lose_health(1, message="崩坏：失去1点体力"),
            ),
            option(
                "减1点体力上限",
                self.change_max_health(-1, message="崩坏：减1点体力上限"),
            ),
        )

    @jian_ji.response_rule(
        layer=10,
        priority=0,
        effect=ResponseRuleOp.FORBID,
        reason="僭极：体力上限不超过你的角色不可响应你使用的牌",
    )
    def overbear(self: BoundPlayer, query: ResponseQuery) -> bool:
        return bool(
            self.alive
            and query.source is not None
            and query.source.id == self.id
            and query.responder.id != self.id
            and query.responder.max_health <= query.source.max_health
        )

    @jian_ji.trigger(
        HEALTH_CHANGED.where(_owner_health_changed),
        activation=TriggerActivation.MANDATORY,
    )
    async def overbear_draw(self: BoundPlayer, event: HealthChange) -> None:
        del event
        if not self.alive:
            return
        await self.draw(1, message="僭极：体力值或体力上限变化后摸一张牌")


_COMPILED = DongZhuo.compile()
SGS_EXTENSION = ExtensionPackage(
    name="diy.user-design.dong-zhuo",
    version="snapshot-2026-12-19-complete.1",
    skills=_COMPILED.skills,
    generals=(
        replace(
            _COMPILED.definition,
            initial_skills=(BAO_XI, RU_JING),
        ),
    ),
)

__all__ = [
    "BAO_XI",
    "BENG_HUAI",
    "JIAN_JI",
    "RU_JING",
    "SGS_EXTENSION",
    "DongZhuo",
]
