"""User-authored DIY draft snapshot: 郭嘉（魏，3/3，十胜十败论）.

Source: user-provided Notion design snapshot, read 2026-12-19 17:45 UTC and
recorded in ``docs/references/user-diy-designs.md``. This module is a
development implementation, not formal rule coverage.

Implemented from the snapshot:

* 〖遗计〗 active clause: in the owner's play phase, optionally choose a living
  role that does not yet hold 〖胜论〗; on commit grant a permanent 〖胜论〗
  grant and reduce the owner's maximum health by one. At maximum health 1 the
  authored cost is still executable: it reaches 0 and enters the shared
  unrescuable direct-death path after the grant has taken effect.
* 〖遗计〗 end-phase clause: once per scheduler round, explicitly confirm and
  choose a living role holding 〖胜论〗 to receive a queued extra turn.
* 〖胜论〗 locked clause: while a grant holder is in their own play phase,
  each logical card name can be used at most once in that concrete phase.
* 〖胜论〗 second clause: an uninjured grant holder may use two same-suit hand
  cards as any ordinary trick implemented by the production slice, including
  converting them into a 〖无懈可击〗 response in a nullification window.

Partial/unimplemented boundary:

* 〖胜论〗 covers the ordinary tricks implemented in this slice; unimplemented
  ordinary tricks and rule-set version differences remain outside the slice.
* Interaction between the per-name cap and an unlimited-use modifier (for
  example 〖咆哮〗 or 【诸葛连弩】) follows the shared modifier composition in
  this slice; the pending historical interpretation of positive modifier
  conflicts is not silently resolved by this development example.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sgs.contracts.ids import CardId, SkillId
from sgs.rules.authoring import (
    PER_NAME_USE_LIMIT_KEY,
    TURN_END,
    BoundPlayer,
    CardOperation,
    Exactly,
    General,
    ModifierOp,
    RuleViolation,
    Skill,
    SkillTag,
    ViewAsOrigin,
    select,
)
from sgs.rules.sdk import ExtensionPackage, ModifierSpec, VirtualCard

SHENG_LUN = SkillId("diy.user_design.guo_jia.sheng_lun")
YI_JI = SkillId("diy.user_design.guo_jia.yi_ji")
_EXTRA_TURN_ROUND_COUNTER = "extra_turn_round_token"
SHENG_LUN_ORDINARY_TRICKS = frozenset(
    {
        "无懈可击",
        "过河拆桥",
        "铁索连环",
        "顺手牵羊",
        "无中生有",
        "决斗",
        "南蛮入侵",
        "火攻",
        "五谷丰登",
        "借刀杀人",
        "万箭齐发",
        "桃园结义",
    }
)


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
        and token is not None
        and owner.counter(_EXTRA_TURN_ROUND_COUNTER) != token
        and _sheng_lun_holders(owner)
    )


class GuoJia(General):
    id = "diy.user_design.guo_jia"
    name = "郭嘉"
    faction = "魏"
    max_health = 3

    sheng_lun = Skill(
        "胜论",
        id=SHENG_LUN,
        description="用户设计快照：每种牌名出牌阶段限使用一次；未受伤时两张同花色手牌可当普通锦囊牌使用。",
        tags=(SkillTag.LOCKED,),
    )
    yi_ji = Skill(
        "遗计",
        id=YI_JI,
        description="用户设计快照：授予永久胜论并减体力上限；每轮一次额外回合。",
    )

    @sheng_lun.modifier()
    def sheng_lun_use_limit() -> ModifierSpec:
        return ModifierSpec(
            key=PER_NAME_USE_LIMIT_KEY,
            layer=0,
            priority=0,
            op=ModifierOp.SET,
            value=1,
            reason="胜论：出牌阶段每种牌名限使用一次",
        )

    @sheng_lun.view_as()
    def sheng_lun_conversion(self: BoundPlayer, use: str) -> Iterable[VirtualCard]:
        if use != "play" or not self.alive or self.hp != self.max_hp:
            return ()
        context = self.view_as_context
        if context is None or context.origin is ViewAsOrigin.PROACTIVE:
            if not self.is_play_phase():
                return ()
        elif context.operation is not CardOperation.USE:
            return ()
        by_suit: dict[str, list[CardId]] = {}
        for card in self.hand:
            by_suit.setdefault(self.card(card).suit, []).append(card)
        offers: list[VirtualCard] = []
        for cards in by_suit.values():
            for first in range(len(cards)):
                for second in range(first + 1, len(cards)):
                    materials = (cards[first], cards[second])
                    offers.extend(
                        VirtualCard(name=name, materials=materials, use=use)
                        for name in sorted(SHENG_LUN_ORDINARY_TRICKS)
                    )
        return tuple(offers)

    @yi_ji.active(
        offer="遗计：令一名未拥有胜论的角色获得胜论，然后减1点体力上限",
        when=lambda self: self.is_play_phase(),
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
        await target.grant_skill(SHENG_LUN)
        await self.change_max_health(-1, message="遗计：减1点体力上限")

    @yi_ji.trigger(TURN_END.where(_can_offer_extra_turn))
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


_COMPILED = GuoJia.compile()
SGS_EXTENSION = ExtensionPackage(
    name="diy.user-design.guo-jia",
    version="snapshot-2026-12-19-complete.2",
    skills=_COMPILED.skills,
    generals=(_COMPILED.definition,),
)

__all__ = ["SGS_EXTENSION", "SHENG_LUN", "YI_JI", "GuoJia"]
