"""User-authored DIY draft snapshot: 董卓（群，4/4，董卓霸京师）.

Source: user-provided Notion design snapshot, read 2026-12-19 17:45 UTC and
recorded in ``docs/references/user-diy-designs.md``. This module is a partial
development implementation, not formal rule coverage.

Implemented from the snapshot:

* 〖入京〗: at the owner's prepare phase, explicitly confirm and awaken only
  while the owner's maximum health is uniquely highest among living roles;
  draw up to maximum health, lose 〖暴袭〗, and gain 〖崩坏〗 and 〖僭极〗.
* 〖崩坏〗: mandatory end-phase choice to lose one health or reduce maximum
  health by one.
* 〖僭极〗 response clause: roles whose maximum health is not greater than the
  owner's cannot respond to cards the owner uses.

Partial/unimplemented boundary:

* 〖暴袭〗 is registered as declared content only. The shared card-target
  window carrying black-card evidence and its nested discard/damage/max-health
  lifecycle are not yet implemented, so no activation is offered.
* 〖僭极〗's draw clause after a health or maximum-health change is not yet
  attached. Its timing relative to dying, nested changes and simultaneous
  health/maximum changes needs an explicit shared milestone and independent
  verification before implementation.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from sgs.contracts.ids import SkillId
from sgs.rules.authoring import (
    PHASE_END,
    PHASE_START,
    BoundPlayer,
    General,
    ResponseQuery,
    ResponseRuleOp,
    Skill,
    SkillTag,
    option,
)
from sgs.rules.sdk import ExtensionPackage, SkillDef

BAO_XI = SkillId("diy.user_design.dong_zhuo.bao_xi")
RU_JING = SkillId("diy.user_design.dong_zhuo.ru_jing")
BENG_HUAI = SkillId("diy.user_design.dong_zhuo.beng_huai")
JIAN_JI = SkillId("diy.user_design.dong_zhuo.jian_ji")
_AWAKENED_COUNTER = "awakened"


def _is_unique_highest_max_health(owner: BoundPlayer) -> bool:
    return bool(owner.alive) and all(
        member.max_hp < owner.max_hp
        for member in owner.players
        if member.id != owner.id and member.alive
    )


def _prepare_phase_of_owner(owner: BoundPlayer, event: Any) -> bool:
    payload = getattr(event, "payload", {})
    return bool(
        owner.counter(_AWAKENED_COUNTER) == 0
        and _is_unique_highest_max_health(owner)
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


class DongZhuo(General):
    id = "diy.user_design.dong_zhuo"
    name = "董卓"
    faction = "群"
    max_health = 4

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
        description="用户设计草案（部分实现）：体力上限不超过你的角色不可响应你使用的牌。",
        tags=(SkillTag.LOCKED,),
    )

    @ru_jing.trigger(PHASE_START.where(_prepare_phase_of_owner))
    async def awaken(self: BoundPlayer, event: Any) -> None:
        del event
        # Recheck after same-window earlier listeners before committing a charge.
        if self.counter(_AWAKENED_COUNTER) != 0 or not _is_unique_highest_max_health(self):
            return
        if not await self.invoke(
            "是否发动【入京】觉醒？",
            accept_label="发动入京",
            decline_label="不发动",
            key="awaken",
        ):
            return
        await self.set_counter(_AWAKENED_COUNTER, 1)
        before_hand = len(self.hand)
        needed = max(0, self.max_hp - before_hand)
        drawn: tuple[int, ...] = ()
        if needed > 0:
            drawn = tuple(
                int(card) for card in await self.draw(needed, message="入京：将手牌摸至体力上限")
            )
        had_bao_xi = self.has_skill(BAO_XI)
        if had_bao_xi:
            await self.revoke_skill(BAO_XI, message="入京：失去暴袭")
        await self.grant_skill(BENG_HUAI)
        await self.grant_skill(JIAN_JI)
        await self.record_use(
            summary="入京：觉醒，摸牌至体力上限并替换技能",
            details={
                "drawn": list(drawn),
                "lost": [str(BAO_XI)] if had_bao_xi else [],
                "declared_but_unimplemented": [str(BAO_XI)],
                "gained": [str(BENG_HUAI), str(JIAN_JI)],
                "max_health": int(self.max_hp),
            },
        )

    @beng_huai.trigger(PHASE_END.where(_end_phase_of_owner))
    async def collapse(self: BoundPlayer, event: Any) -> None:
        del event
        if not self.alive:
            return
        await self.commit_skill()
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


_COMPILED = DongZhuo.compile()
_BAO_XI_DEFINITION = SkillDef(
    id=BAO_XI,
    display_name="暴袭",
    description="用户设计草案（未实现自身条款）：目前作为可由入京失去的技能身份。",
)
SGS_EXTENSION = ExtensionPackage(
    name="diy.user-design.dong-zhuo",
    version="snapshot-2026-12-19-partial",
    skills=(_BAO_XI_DEFINITION, *_COMPILED.skills),
    generals=(
        replace(
            _COMPILED.definition,
            skills=(BAO_XI, *_COMPILED.definition.skills),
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
