"""Original synthetic general used for reproducible development experiments.

This is an invented mechanism, not a transcription or adaptation of existing
character text. Lantern Warden's active skill:

1. once per play phase, discard one hand card as a cost;
2. draw one card;
3. if a same-suit pair remains in hand, select one pair;
4. if that pair is red and the owner is wounded, recover one health.

The public ``select_cards(...).same_property("suit")`` declaration exercises
structured public constraints on the production rule path. This file is
trusted development content and is not part of formal rule coverage.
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
        offer="灯契：弃一张手牌并摸一张；若选出一对同花色牌，红色且已受伤时回复1点体力",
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
        await self.draw(1, message="灯契：摸一张牌")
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
            pair_suit = self.card(picked[0]).suit
            if pair_suit in _RED_SUITS and self.hp < self.max_hp:
                await self.recover(self, 1, message="灯契：赤色余辉回复1点体力")


SGS_EXTENSION = ExtensionPackage.from_generals(
    name="diy.original.lantern.full",
    version="1",
    generals=(LanternWarden,),
)

__all__ = ["LANTERN_COVENANT", "SGS_EXTENSION", "LanternWarden"]
