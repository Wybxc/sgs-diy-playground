"""华佗：急救（回合外红色手牌视为【桃】）与青囊（出牌阶段弃牌回复）。"""

from __future__ import annotations

from collections.abc import Iterable

from sgs.contracts.ids import SkillId
from sgs.rules.domain import BoundPlayer, RecoveryOutcome, is_red, option
from sgs.rules.sdk import (
    CardZone,
    General,
    OncePerTurn,
    SelectedCards,
    SelectOwnCards,
    Skill,
    VirtualCard,
)

JIJIU = SkillId("standard.jijiu")
QINGNANG = SkillId("standard.qingnang")


class HuaTuo(General):
    id = "standard.hua_tuo"
    name = "华佗"
    faction = "群"
    gender = "male"
    max_health = 3

    jijiu_skill = Skill("急救", id=JIJIU)
    qingnang_skill = Skill("青囊", id=QINGNANG)

    @jijiu_skill.view_as()
    def jijiu(self: BoundPlayer, use: str) -> Iterable[VirtualCard]:
        if use != "play" or self.is_current_player():
            return ()
        proposed: list[VirtualCard] = []
        for card in self.hand:
            physical = self.card(card)
            if is_red(physical) and physical.name != "桃":
                proposed.append(VirtualCard(name="桃", materials=(card,), use=use))
        return tuple(proposed)

    @qingnang_skill.active(
        offer="青囊：弃置一张手牌，令一名已受伤角色回复1点体力",
        when=lambda self: (
            self.is_play_phase()
            and any(member.alive and member.hp < member.max_hp for member in self.players)
        ),
        parameters=SelectOwnCards(
            prompt="青囊：选择一张手牌弃置",
            zones=frozenset({CardZone.HAND}),
            minimum=1,
            maximum=1,
            key="discard",
            options_prompt="青囊：请选择要弃置的手牌",
        ),
        limit=OncePerTurn(),
    )
    async def qingnang(self: BoundPlayer, selected: SelectedCards) -> None:
        await self.discard_selected(selected, message="青囊：弃置一张手牌")
        options = tuple(
            option(
                f"令{member.name}回复1点体力",
                self.recover(member, 1, message="青囊：回复1点体力"),
            )
            for member in self.players
            if member.alive and member.hp < member.max_hp
        )
        outcome: RecoveryOutcome = await self.choose_one(
            "青囊：选择回复体力的角色", *options, auto_single=True
        )
        await self.record_use(
            summary="青囊：弃置一张手牌并令一名角色回复体力",
            details={
                "discarded": [int(card) for card in selected.cards],
                "target": int(outcome.target),
                "recovered": outcome.recovered,
            },
        )
