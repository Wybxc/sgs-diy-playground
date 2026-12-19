"""User-authored DIY draft snapshot: 郭嘉（魏，3/3，十胜十败论）.

Source: user-provided Notion design snapshot, read 2026-12-19 17:45 UTC and
recorded in ``docs/references/user-diy-designs.md``. This module is a partial
development implementation, not formal rule coverage.

Implemented from the snapshot:

* 〖遗计〗 active clause: in the owner's play phase, optionally choose a living
  role that does not yet hold 〖胜论〗; on commit grant a permanent 〖胜论〗
  grant and reduce the owner's maximum health by one.
* 〖遗计〗 end-phase clause: once per scheduler round, explicitly confirm and
  choose a living role holding 〖胜论〗 to receive a queued extra turn.

Partial/unimplemented boundary:

* 〖胜论〗 is registered as a permanent, grantable data-only skill identity for
  〖遗计〗 ownership checks. Its own executable clauses (per-card-name play-phase
  limit and same-suit two-card conversion to ordinary tricks) are not yet
  implemented, so granting it currently produces no use options or
  modifications. It must not be presented as a complete skill.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from sgs.contracts.ids import SkillId
from sgs.rules.authoring import (
    PHASE_END,
    BoundPlayer,
    Exactly,
    General,
    RuleViolation,
    Skill,
    SkillTag,
    select,
)
from sgs.rules.sdk import ExtensionPackage, SkillDef

SHENG_LUN = SkillId("diy.user_design.guo_jia.sheng_lun")
YI_JI = SkillId("diy.user_design.guo_jia.yi_ji")
_EXTRA_TURN_ROUND_COUNTER = "extra_turn_round_token"


def _event_round_token(event: Any) -> int | None:
    payload = getattr(event, "payload", {})
    if not isinstance(payload, dict):
        return None
    value = payload.get("round")
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value + 1


def _sheng_lun_holders(owner: BoundPlayer) -> tuple[BoundPlayer, ...]:
    return tuple(member for member in owner.players if member.alive and member.has_skill(SHENG_LUN))


def _can_offer_extra_turn(owner: BoundPlayer, event: Any) -> bool:
    payload = getattr(event, "payload", {})
    token = _event_round_token(event)
    return bool(
        owner.alive
        and isinstance(payload, dict)
        and payload.get("phase") == "end"
        and token is not None
        and owner.counter(_EXTRA_TURN_ROUND_COUNTER) != token
        and _sheng_lun_holders(owner)
    )


class GuoJia(General):
    id = "diy.user_design.guo_jia"
    name = "郭嘉"
    faction = "魏"
    max_health = 3

    yi_ji = Skill(
        "遗计",
        id=YI_JI,
        description="用户设计草案（部分实现）：授予永久胜论并减体力上限；每轮一次额外回合。",
    )

    @yi_ji.active(
        offer="遗计：令一名未拥有胜论的角色获得胜论，然后减1点体力上限",
        when=lambda self: self.is_play_phase() and self.max_hp > 1,
        parameters=select(
            lambda owner: tuple(
                member
                for member in owner.players
                if member.alive and not member.has_skill(SHENG_LUN)
            ),
            count=Exactly(1),
            prompt="遗计：选择一名未拥有胜论的存活角色",
            options_prompt="遗计：请选择获得胜论的角色",
            label=lambda member: member.name,
            key="gift_target",
            optional=True,
        ),
    )
    async def bestow(self: BoundPlayer, selected: tuple[BoundPlayer, ...]) -> None:
        target = self.player(selected[0].id)
        if not target.alive or target.has_skill(SHENG_LUN):
            msg = "遗计目标已死亡或已经拥有胜论"
            raise RuleViolation(msg)
        if self.max_hp <= 1:
            msg = "遗计无法将体力上限降至1以下"
            raise RuleViolation(msg)
        await target.grant_skill(SHENG_LUN)
        new_max = await self.change_max_health(-1, message="遗计：减1点体力上限")
        await self.record_use(
            summary="遗计：令一名角色获得胜论，并减1点体力上限",
            details={
                "target": int(target.id),
                "granted": str(SHENG_LUN),
                "max_health": int(new_max),
            },
        )

    @yi_ji.trigger(PHASE_END.where(_can_offer_extra_turn))
    async def grant_extra_turn(self: BoundPlayer, event: Any) -> None:
        if not self.alive or not _can_offer_extra_turn(self, event):
            return
        token = _event_round_token(event)
        if token is None:
            return
        if not await self.invoke(
            "是否发动【遗计】令一名拥有【胜论】的角色执行一个额外回合？",
            accept_label="发动遗计",
            decline_label="不发动",
            key="extra_turn",
        ):
            return
        picked = await self.select(
            select(
                _sheng_lun_holders,
                count=Exactly(1),
                prompt="遗计：选择一名拥有胜论的存活角色",
                options_prompt="遗计：请选择执行额外回合的角色",
                label=lambda member: member.name,
                key="extra_turn_target",
            )
        )
        assert picked is not None
        target = self.player(picked[0].id)
        await self.schedule_extra_turn(target)
        await self.set_counter(_EXTRA_TURN_ROUND_COUNTER, token)
        await self.record_use(
            summary="遗计：令一名拥有胜论的角色执行一个额外回合",
            details={
                "target": int(target.id),
                "round": token - 1,
            },
        )


_COMPILED = GuoJia.compile()
_SHENG_LUN_DEFINITION = SkillDef(
    id=SHENG_LUN,
    display_name="胜论",
    description="用户设计草案（未实现自身条款）：目前仅作为可由遗计永久授予的技能身份。",
    tags=frozenset({SkillTag.LOCKED}),
)
SGS_EXTENSION = ExtensionPackage(
    name="diy.user-design.guo-jia",
    version="snapshot-2026-12-19-partial",
    skills=(_SHENG_LUN_DEFINITION, *_COMPILED.skills),
    generals=(
        replace(
            _COMPILED.definition,
            skills=(SHENG_LUN, *_COMPILED.definition.skills),
        ),
    ),
)

__all__ = ["SGS_EXTENSION", "SHENG_LUN", "YI_JI", "GuoJia"]
