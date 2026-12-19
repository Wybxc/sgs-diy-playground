"""Control variant of the original Lantern Warden development general.

Everything except the red-pair recovery is intentionally identical to
``lantern_warden_full.py``: same general/skill identity, eligibility, cost,
draw and same-suit selection. This is a controlled development comparison,
not a complete game character and not formal rule coverage.
"""

from __future__ import annotations

from sgs.contracts.ids import CardId, SkillId
from sgs.rules.authoring import Exactly, select_cards
from sgs.rules.domain import BoundPlayer
from sgs.rules.sdk import (
    CardZone,
    ExtensionPackage,
    General,
    OncePerTurn,
    SelectedCards,
    SelectOwnCards,
    Skill,
)

LANTERN_COVENANT = SkillId("diy.original.lantern_warden.lantern_covenant")
_RED_SUITS = frozenset({"heart", "diamond"})


def _hand(owner: BoundPlayer) -> tuple[CardId, ...]:
    return owner.hand


def _has_same_suit_pair(owner: BoundPlayer) -> bool:
    suits = [owner.card(card).suit for card in owner.hand]
    return len(suits) > len(set(suits))


class LanternWarden(General):
    id = "diy.original.lantern_warden"
    name = "灯契师"
    faction = "原创"
    max_health = 4

    lantern = Skill("灯契", id=LANTERN_COVENANT)

    @lantern.active(
        offer="灯契（对照）：弃一张手牌并摸一张；若选出一对同花色牌，记录颜色但不回复",
        when=lambda self: self.is_play_phase() and bool(self.hand),
        parameters=SelectOwnCards(
            prompt="灯契：选择一张手牌作为代价",
            zones=frozenset({CardZone.HAND}),
            minimum=1,
            maximum=1,
            key="cost",
            options_prompt="灯契：请选择要弃置的代价牌",
        ),
        limit=OncePerTurn(),
    )
    async def lantern_covenant(self: BoundPlayer, selected: SelectedCards) -> None:
        await self.discard_selected(selected, message="灯契：弃置一张手牌作为代价")
        drawn = await self.draw(1, message="灯契：摸一张牌")
        pair: tuple[CardId, ...] = ()
        pair_suit: str | None = None
        if _has_same_suit_pair(self):
            picked = await self.select(
                select_cards(
                    _hand,
                    count=Exactly(2),
                    prompt="灯契：选择两张同花色手牌",
                    options_prompt="灯契：请选择两张同花色手牌",
                    key="pair",
                ).same_property("suit")
            )
            assert picked is not None
            pair = picked
            pair_suit = self.card(pair[0]).suit
        await self.record_use(
            summary="灯契对照：弃一摸一并记录同花色结果",
            details={
                "cost": [int(card) for card in selected.cards],
                "drawn": [int(card) for card in drawn],
                "pair": [int(card) for card in pair],
                "pair_suit": pair_suit,
                "healed": 0,
            },
        )


SGS_EXTENSION = ExtensionPackage.from_generals(
    name="diy.original.lantern.control",
    version="1",
    generals=(LanternWarden,),
)

__all__ = ["LANTERN_COVENANT", "SGS_EXTENSION", "LanternWarden"]
