"""孙尚香：结姻与枭姬（失去装备区牌后的可重复摸牌触发）。"""

from __future__ import annotations

from typing import Any

from sgs.contracts.ids import SkillId
from sgs.rules.domain import CARDS_MOVED, BoundPlayer, option
from sgs.rules.sdk import (
    CardZone,
    General,
    OncePerPhase,
    SelectedCards,
    SelectOwnCards,
    Skill,
)

JIEYIN = SkillId("standard.jieyin")
XIAOJI = SkillId("standard.xiaoji")


def _lost_equipment_count(owner: BoundPlayer, event: Any) -> int:
    payload = getattr(event, "payload", None)
    if not isinstance(payload, dict):
        return 0
    moves = payload.get("moves")
    if not isinstance(moves, list):
        return 0
    return sum(
        1
        for move in moves
        if isinstance(move, dict)
        and move.get("from_kind") == "equipment"
        and move.get("from_owner") == int(owner.id)
    )


_XIAOJI_WINDOW = CARDS_MOVED.up_to(_lost_equipment_count)


class SunShangXiang(General):
    id = "standard.sun_shang_xiang"
    name = "孙尚香"
    faction = "吴"
    gender = "female"
    max_health = 3

    jieyin_skill = Skill("结姻", id=JIEYIN)
    xiaoji_skill = Skill("枭姬", id=XIAOJI)

    @jieyin_skill.active(
        offer="结姻：弃置两张手牌，令一名已受伤男性角色与你各回复1点体力",
        when=lambda self: (
            self.is_play_phase()
            and len(self.hand) >= 2
            and any(
                member.alive
                and member.id != self.id
                and member.gender == "male"
                and member.hp < member.max_hp
                for member in self.players
            )
        ),
        parameters=SelectOwnCards(
            prompt="结姻：选择两张手牌弃置",
            zones=frozenset({CardZone.HAND}),
            minimum=2,
            maximum=2,
            key="discard",
            options_prompt="结姻：请选择要弃置的两张手牌",
        ),
        limit=OncePerPhase(),
    )
    async def jieyin(self: BoundPlayer, selected: SelectedCards) -> None:
        await self.discard_selected(selected, message="结姻：弃置两张手牌")
        options = tuple(
            option(
                f"令{member.name}与你各回复1点体力",
                self.recover(member, 1, message="结姻：回复1点体力"),
            )
            for member in self.players
            if (
                member.alive
                and member.id != self.id
                and member.gender == "male"
                and member.hp < member.max_hp
            )
        )
        await self.choose_one("结姻：选择已受伤的男性角色", *options, auto_single=True)
        if self.hp < self.max_hp:
            await self.recover(self, 1, message="结姻：回复1点体力")

    @xiaoji_skill.trigger(_XIAOJI_WINDOW)
    async def xiaoji(self: BoundPlayer, event: Any) -> None:
        del event
        if not await self.invoke(
            "是否发动【枭姬】摸两张牌？",
            accept_label="发动【枭姬】",
            decline_label="不发动",
            key="activate",
        ):
            return
        await self.draw(2, message="枭姬：摸两张牌")
