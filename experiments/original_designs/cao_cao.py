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

Partial/unimplemented boundary:

* Card-type metadata is not yet exposed through the public author query API.
  The conversion therefore offers cards currently in the owner's equipment
  zone, not equipment-type cards in hand; this is an explicit partial scope.
* 〖献刀〗 is not implemented here. Its referenced 〖奸雄〗 text, temporary skill
  grant expiry, and the independent "next damage recovery" effect require
  separately reviewed rules/API before implementation.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.rules.authoring import (
    PHASE_START,
    BoundPlayer,
    Exactly,
    General,
    PublicSourceZone,
    ResponsePurpose,
    ResponseRuleModifier,
    ResponseRuleOp,
    Skill,
    UsePermission,
    UseRuleEffect,
    UseWaiver,
    select,
)
from sgs.rules.sdk import ExtensionPackage, VirtualCard

MOU_CI = SkillId("diy.user_design.cao_cao.mou_ci")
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
        moved = await self.obtain_card(
            choice.card,
            from_player=self.player(choice.owner),
            from_zone=PublicSourceZone.EQUIPMENT,
            message="谋刺：获得一名角色装备区的牌",
        )
        await self.record_use(
            summary="谋刺：获得一名角色装备区的一张牌",
            details={
                "source_player": int(choice.owner),
                "obtained": [int(card) for card in moved],
            },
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


SGS_EXTENSION = ExtensionPackage.from_generals(
    name="diy.user-design.cao-cao",
    version="snapshot-2026-12-19-partial",
    generals=(CaoCao,),
)

__all__ = ["MOU_CI", "SGS_EXTENSION", "CaoCao"]
