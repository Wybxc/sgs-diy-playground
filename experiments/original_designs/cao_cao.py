"""User-authored DIY draft snapshot: 曹操（群，3/3，孟德献刀）.

Source: user-provided Notion design snapshot, read 2026-12-19 17:45 UTC and
recorded in ``docs/references/user-diy-designs.md``. This file is a partial
development implementation, not formal rule coverage.

Implemented from the snapshot:

* 〖谋刺〗 has two independent capabilities. At the start of the owner's play
  phase, the owner may explicitly confirm and obtain one currently face-up
  equipment-zone card from any living character into their hand. Separately,
  the owner's equipment-zone cards can be offered as Slash uses with typed
  no-range/no-use-limit permission and a rule effect bound to that exact
  CardUseId forbidding responses. The conversion does not require the Slash
  material to be the card obtained by the play-start trigger.
* 〖献刀〗 is an optional once-per-play-phase active skill. On commit it grants
  the standard 〖奸雄〗 skill (stable id ``standard.jianxiong``) to one living
  character until the current turn ends, using a real temporary skill grant
  with an independent expiry effect. It separately applies a one-shot
  after-damage recovery rule effect: the next actual damage taken by that
  character in this turn recovers up to the equal amount after the normal
  damage-after triggers, and the effect is consumed. The 〖奸雄〗 grant and
  the recovery effect have independent RuleEffect/identity lifecycles.

Partial/unimplemented boundary:

* Card-type metadata is not yet exposed through the public author query API.
  The conversion therefore offers cards currently in the owner's equipment
  zone, not equipment-type cards in hand; this is an explicit partial scope.
* 〖献刀〗 requires a content bundle that also provides ``standard.jianxiong``
  (for example the trusted ``generals`` reference package). When that
  definition is absent, the active capability is unavailable rather than
  forging or copying another skill definition.
* Open interpretations for confirmation: whether targeting a character that
  already holds 〖奸雄〗 should refresh or stack a temporary grant (currently
  no duplicate instance is added, while the independent recovery effect is
  still applied); whether a lethal damage event that kills the target before
  recovery consumes the one-shot effect (currently it is consumed without
  healing); and exact ordering relative to other same-timing after-damage
  triggers (currently normal damage-after triggers run first, then matching
  recovery effects in rule-effect id order).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.rules.authoring import (
    PHASE_START,
    TURN_END,
    AfterDamageRecovery,
    BoundPlayer,
    Exactly,
    General,
    OncePerPhase,
    PublicSourceZone,
    ResponsePurpose,
    ResponseRuleModifier,
    ResponseRuleOp,
    RuleEffectUntil,
    RuleViolation,
    Skill,
    UsePermission,
    UseRuleEffect,
    UseWaiver,
    select,
)
from sgs.rules.sdk import ExtensionPackage, VirtualCard

MOU_CI = SkillId("diy.user_design.cao_cao.mou_ci")
XIAN_DAO = SkillId("diy.user_design.cao_cao.xian_dao")
JIANXIONG = SkillId("standard.jianxiong")
_SLASH = "杀"


@dataclass(frozen=True, slots=True)
class _EquipmentChoice:
    owner: PlayerId
    card: CardId
    label: str


def _equipment_choices(owner: BoundPlayer) -> tuple[_EquipmentChoice, ...]:
    choices: list[_EquipmentChoice] = []
    for member in owner.players:
        if not member.alive:
            continue
        for card in member.equipment:
            choices.append(
                _EquipmentChoice(member.id, card, f"{member.name}的{owner.card(card).name}")
            )
    return tuple(choices)


def _can_obtain_at_play_start(owner: BoundPlayer, event: object) -> bool:
    payload = getattr(event, "payload", {})
    return bool(
        isinstance(payload, dict)
        and payload.get("player") == int(owner.id)
        and payload.get("phase") == "play"
        and any(member.alive and bool(member.equipment) for member in owner.players)
    )


class CaoCao(General):
    id = "diy.user_design.cao_cao"
    name = "曹操"
    faction = "群"
    max_health = 3

    mou_ci = Skill(
        "谋刺",
        id=MOU_CI,
        description="用户设计草案（部分实现）：获得装备与将装备牌当杀为两项独立能力。",
    )
    xian_dao = Skill(
        "献刀",
        id=XIAN_DAO,
        description=(
            "用户设计快照：出牌阶段限一次，可令一名角色获得〖奸雄〗直到此回合结束，"
            "且其于本回合下一次受到伤害后回复等量的体力。"
        ),
    )

    @mou_ci.trigger(PHASE_START.where(_can_obtain_at_play_start))
    async def obtain_equipment(self: BoundPlayer, event: object) -> None:
        del event
        if not await self.invoke("谋刺：是否获得一名角色装备区的一张牌？", key="take_equipment"):
            return
        picked = await self.select(
            select(
                _equipment_choices,
                count=Exactly(1),
                prompt="谋刺：选择要获得的装备牌",
                options_prompt="谋刺：选择目标角色的装备牌",
                label=lambda item: item.label,
                key="take_equipment",
            )
        )
        assert picked is not None
        choice = picked[0]
        await self.obtain_card(
            choice.card,
            from_player=self.player(choice.owner),
            from_zone=PublicSourceZone.EQUIPMENT,
            message="谋刺：获得一名角色装备区的牌",
        )

    @mou_ci.view_as()
    def equipment_as_slash(self: BoundPlayer, use: str) -> Iterable[VirtualCard]:
        if use != "play" or not self.is_play_phase():
            return ()
        owner = self.id
        permission = UsePermission(frozenset({UseWaiver.TARGET_RANGE, UseWaiver.USE_LIMIT}))
        effects = (
            UseRuleEffect(
                ResponseRuleModifier(
                    op=ResponseRuleOp.FORBID,
                    when=lambda query: (
                        query.purpose is ResponsePurpose.EVADE
                        and query.source is not None
                        and query.source.id == owner
                        and query.responder.id != owner
                    ),
                    layer=30,
                    reason="谋刺：此【杀】不可被响应",
                )
            ),
        )
        return tuple(
            VirtualCard(
                name=_SLASH,
                materials=(card,),
                use=use,
                permission=permission,
                rule_effects=effects,
            )
            for card in self.equipment
        )

    @xian_dao.active(
        offer="献刀：令一名角色获得奸雄直到本回合结束，且其本回合下一次受伤后回复等量体力",
        when=lambda self: self.is_play_phase() and self.skill_available(JIANXIONG),
        parameters=select(
            lambda owner: tuple(member for member in owner.players if member.alive),
            count=Exactly(1),
            prompt="献刀：选择一名存活角色",
            options_prompt="献刀：请选择目标角色",
            label=lambda member: member.name,
            key="xian_dao_target",
            optional=True,
        ),
        limit=OncePerPhase(),
    )
    async def xian_dao_effect(self: BoundPlayer, selected: tuple[BoundPlayer, ...]) -> None:
        target = self.player(selected[0].id)
        if not target.alive:
            msg = "献刀目标已死亡"
            raise RuleViolation(msg)
        until = RuleEffectUntil(TURN_END.timing, subject=self.id)
        if not target.has_skill(JIANXIONG):
            await target.grant_skill(JIANXIONG, until=until)
        await target.apply_rule_effect(
            AfterDamageRecovery(
                one_shot=True,
                reason="献刀：本回合下一次受到伤害后回复等量体力",
            ),
            until=until,
        )


SGS_EXTENSION = ExtensionPackage.from_generals(
    name="diy.user-design.cao-cao",
    version="snapshot-2026-12-19-partial.3",
    generals=(CaoCao,),
)

__all__ = ["JIANXIONG", "MOU_CI", "SGS_EXTENSION", "XIAN_DAO", "CaoCao"]
