"""Original synthetic lifecycle mechanic: grant, independent effect, self-revoke.

Wick Inheritor's active skill 薪传 chooses another living character, grants
them the temporary skill 余烬, and installs an independent response permit
that lasts until the shared phase.end milestone. The source then loses 薪传.
The already-created permit remains active after its source skill is gone. The
recipient's temporary 余烬 trigger resolves at phase.end, draws one card and
revokes its own concrete grant instance. This exercises generic author APIs
only and is development content, not a formal rule claim.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sgs.contracts.ids import PlayerId, SkillId
from sgs.rules.authoring import (
    PHASE_END,
    BoundPlayer,
    Exactly,
    General,
    OncePerTurn,
    ResponsePurpose,
    ResponseRuleModifier,
    ResponseRuleOp,
    RuleEffectUntil,
    Skill,
    select,
)
from sgs.rules.sdk import ExtensionPackage

KINDLE = SkillId("diy.original.wick_inheritor.kindle")
EMBER = SkillId("diy.original.wick_inheritor.ember")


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


class WickInheritor(General):
    id = "diy.original.wick_inheritor"
    name = "续灯人"
    faction = "原创"
    max_health = 3

    kindle = Skill("薪传", id=KINDLE)

    @kindle.active(
        offer="薪传：授予一名其他角色【余烬】并建立本阶段响应许可；你失去【薪传】",
        when=lambda self: (
            self.is_play_phase()
            and any(member.alive and member.id != self.id for member in self.players)
        ),
        limit=OncePerTurn(),
    )
    async def kindle_now(self: BoundPlayer) -> None:
        picked = await self.select(
            select(
                _other_living,
                count=Exactly(1),
                prompt="薪传：选择获得【余烬】的角色",
                options_prompt="薪传：选择受传者",
                label=lambda item: item.label,
                key="target",
            )
        )
        assert picked is not None
        target = picked[0]
        owner = self.id
        effect = await self.apply_rule_effect(
            ResponseRuleModifier(
                op=ResponseRuleOp.PERMIT,
                when=lambda query: (
                    query.responder.id == target.id and query.purpose is ResponsePurpose.EVADE
                ),
                layer=100,
                reason="薪传：受传者本阶段的响应许可",
            ),
            until=RuleEffectUntil(PHASE_END.timing, subject=owner),
        )
        granted = await self.player(target.id).grant_skill(EMBER)
        await self.record_use(
            summary="薪传：授予临时【余烬】并留下独立响应许可，随后失去【薪传】",
            details={
                "target": int(target.id),
                "granted_instance": granted,
                "rule_effect": int(effect.id),
            },
        )
        await self.revoke_skill(self.instance, message="薪传：传火完成后失去本技能")


class EmberKeeper(General):
    id = "diy.original.ember_keeper"
    name = "持烬者"
    faction = "原创"
    max_health = 4

    ember = Skill("余烬", id=EMBER)

    @ember.trigger(PHASE_END)
    async def ember_fades(self: BoundPlayer, event: Any) -> None:
        drawn = await self.draw(1, message="余烬：阶段末回响摸一张牌")
        await self.record_use(
            summary="余烬：阶段末回响后自行熄灭",
            details={
                "phase_player": event.payload.get("player"),
                "phase": event.payload.get("phase"),
                "drawn": [int(card) for card in drawn],
            },
        )
        await self.revoke_skill(self.instance, message="余烬：阶段末临时授予结束")


class Bystander(General):
    id = "diy.original.wick_bystander"
    name = "观灯客"
    faction = "原创"
    max_health = 4


SGS_EXTENSION = ExtensionPackage.from_generals(
    name="diy.original.wick-inheritor",
    version="1",
    generals=(WickInheritor, EmberKeeper, Bystander),
)

__all__ = [
    "EMBER",
    "KINDLE",
    "SGS_EXTENSION",
    "Bystander",
    "EmberKeeper",
    "WickInheritor",
]
