"""Original synthetic mechanic: convert one equipped material into a full Slash use.

Shadow Artisan's active skill 谋刺 consumes one equipment-zone card as the
converted material for a complete production Slash use. During that use only,
a temporary response rule forbids other characters from answering the
converted attack. The rule is revoked after the use returns normally; it is
not an arbitrary use-waiver and the skill never assembles attack settlement by
hand. This is original development content, not formal rule coverage.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from sgs.contracts.ids import PlayerId, SkillId
from sgs.rules.authoring import (
    BoundPlayer,
    Exactly,
    General,
    ResponsePurpose,
    ResponseRuleModifier,
    ResponseRuleOp,
    Skill,
    UsePermission,
    UseWaiver,
    select,
)
from sgs.rules.sdk import (
    CardZone,
    ExtensionPackage,
    SelectedCards,
    SelectOwnCards,
    VirtualCard,
)

MOU_CI = SkillId("diy.original.shadow_artisan.mou_ci")
_SLASH = "杀"


@dataclass(frozen=True, slots=True)
class _Target:
    id: PlayerId
    label: str


def _other_living(owner: BoundPlayer) -> tuple[_Target, ...]:
    return tuple(
        _Target(member.id, member.name)
        for member in owner.players
        if member.alive and member.id != owner.id
    )


class ShadowArtisan(General):
    id = "diy.original.shadow_artisan"
    name = "铸影师"
    faction = "原创"
    max_health = 4

    mou_ci = Skill("谋刺", id=MOU_CI)

    @mou_ci.view_as()
    def equipment_as_strike(self: BoundPlayer, use: str) -> Iterable[VirtualCard]:
        if use != "play":
            return ()
        return tuple(
            VirtualCard(name=_SLASH, materials=(card,), use=use) for card in self.equipment
        )

    @mou_ci.active(
        offer="谋刺：取一件装备视为【杀】使用，本次攻击不可响应",
        when=lambda self: self.is_play_phase() and bool(self.equipment),
        parameters=SelectOwnCards(
            prompt="谋刺：选择一件装备作为转化材料",
            zones=frozenset({CardZone.EQUIPMENT}),
            minimum=1,
            maximum=1,
            key="material",
            options_prompt="谋刺：请选择装备区的材料",
        ),
        limit=None,
    )
    async def mou_ci_now(self: BoundPlayer, selected: SelectedCards) -> None:
        picked = await self.select(
            select(
                _other_living,
                count=Exactly(1),
                prompt="谋刺：选择【杀】的目标",
                options_prompt="谋刺：选择目标",
                label=lambda item: item.label,
                key="target",
            )
        )
        assert picked is not None
        target = picked[0]
        owner = self.id
        instance = self.instance
        effect = await self.apply_rule_effect(
            ResponseRuleModifier(
                op=ResponseRuleOp.FORBID,
                when=lambda query: (
                    query.purpose is ResponsePurpose.EVADE
                    and query.source_skill == MOU_CI
                    and query.source_instance == instance
                    and query.source is not None
                    and query.source.id == owner
                    and query.responder.id != owner
                ),
                layer=30,
                reason="谋刺：本次转化【杀】不可响应",
            )
        )
        try:
            execution = await self.use_card(
                _SLASH,
                selected.cards,
                (target.id,),
                converted=True,
                permission=UsePermission(frozenset({UseWaiver.TARGET_RANGE, UseWaiver.USE_LIMIT})),
                reason="diy.original.shadow_artisan/mou_ci",
            )
        finally:
            await self.revoke_rule_effect(effect)
        await self.record_use(
            summary="谋刺：以装备为材料使用转化【杀】并关闭本次响应窗口",
            details={
                "material": [int(card) for card in selected.cards],
                "target": int(target.id),
                "card_use": int(execution.use.id),
                "effects": [int(item.id) for item in execution.effects],
                "converted": execution.committed.logical.virtual,
                "rule_effect": int(effect.id),
            },
        )


SGS_EXTENSION = ExtensionPackage.from_generals(
    name="diy.original.shadow-artisan",
    version="1",
    generals=(ShadowArtisan,),
)

__all__ = ["MOU_CI", "SGS_EXTENSION", "ShadowArtisan"]
