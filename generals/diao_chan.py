"""貂蝉：离间（令两名男性角色进行一场无实体牌的【决斗】）与闭月。"""

from __future__ import annotations

from typing import Any

from sgs.contracts.ids import CardId, SkillId
from sgs.rules.domain import PHASE_START, BoundPlayer, Exactly, select, select_cards
from sgs.rules.sdk import General, OncePerPhase, Skill

LIJIAN = SkillId("standard.lijian")
BIYUE = SkillId("standard.biyue")
_DUEL = "决斗"

_BIYUE_TRIGGER = PHASE_START.where(
    lambda self, event: bool(event.actor == self.id and event.payload.get("phase") == "end")
)


def _living_males(owner: BoundPlayer) -> tuple[BoundPlayer, ...]:
    return tuple(
        member
        for member in owner.players
        if member.alive and member.hp > 0 and member.gender == "male"
    )


def _legal_lijian_pairs(owner: BoundPlayer) -> tuple[tuple[BoundPlayer, BoundPlayer], ...]:
    males = _living_males(owner)
    return tuple(
        (actor, target)
        for actor in males
        for target in males
        if actor.id != target.id and actor.can_target(_DUEL, target)
    )


def _can_lijian(owner: BoundPlayer) -> bool:
    return bool(
        owner.is_play_phase() and (owner.hand or owner.equipment) and _legal_lijian_pairs(owner)
    )


class DiaoChan(General):
    id = "standard.diao_chan"
    name = "貂蝉"
    faction = "群"
    gender = "female"
    max_health = 3

    lijian_skill = Skill("离间", id=LIJIAN)
    biyue_skill = Skill("闭月", id=BIYUE)

    @lijian_skill.active(
        offer="离间：弃置一张牌，令两名男性角色进行一场【决斗】",
        when=_can_lijian,
        parameters=select_cards(
            lambda owner: (*owner.hand, *owner.equipment),
            count=Exactly(1),
            prompt="离间：选择一张牌弃置",
            options_prompt="离间：请选择要弃置的牌",
            key="discard",
        ),
        limit=OncePerPhase(),
    )
    async def lijian(self: BoundPlayer, selected: tuple[CardId, ...]) -> None:
        if not self.alive or not selected:
            return
        await self.discard_cards(selected[0], message="离间：弃置一张牌")
        if not self.alive:
            return
        pairs = _legal_lijian_pairs(self)
        if not pairs:
            return
        actors: list[BoundPlayer] = []
        seen_actors: set[int] = set()
        for actor, _ in pairs:
            if actor.id in seen_actors:
                continue
            seen_actors.add(actor.id)
            actors.append(actor)
        actor_pick = await self.select(
            select(
                tuple(actors),
                count=Exactly(1),
                prompt="离间：选择使用【决斗】的男性角色",
                options_prompt="离间：请选择 A",
                label=lambda member: member.name,
                key="actor",
            )
        )
        if actor_pick is None:
            return
        actor = self.player(actor_pick[0].id)
        targets = tuple(target for pair_actor, target in pairs if pair_actor.id == actor.id)
        target_pick = await self.select(
            select(
                targets,
                count=Exactly(1),
                prompt="离间：选择【决斗】的目标男性角色",
                options_prompt="离间：请选择 B",
                label=lambda member: member.name,
                key="target",
            )
        )
        if target_pick is None:
            return
        target = self.player(target_pick[0].id)
        if not (
            actor.alive
            and actor.hp > 0
            and target.alive
            and target.hp > 0
            and actor.can_target(_DUEL, target)
        ):
            return
        await self.request_generated_card_use(
            actor,
            _DUEL,
            (target.id,),
            reason="离间：A 对 B 使用无对应实体牌的【决斗】",
        )

    @biyue_skill.trigger(_BIYUE_TRIGGER)
    async def biyue(self: BoundPlayer, event: Any) -> None:
        del event
        if not self.alive:
            return
        accepted = await self.invoke(
            "是否发动【闭月】摸一张牌？",
            accept_label="发动【闭月】",
            decline_label="不发动",
            key="activate",
        )
        if not accepted:
            return
        await self.draw(1, message="闭月：摸一张牌")
