"""Domain card-draw operations for the non-official runtime slice.

These operations implement the fixture profile's recycle behaviour. They are
not yet the frozen official reshuffle/draw rules of S0.5.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.engine.state import ZoneKind, ZoneRef

from .errors import RuleViolation

if TYPE_CHECKING:
    from .context import RuleContext

DECK = ZoneRef(ZoneKind.DECK)
DISCARD = ZoneRef(ZoneKind.DISCARD)


async def move_to_recycled_deck(
    ctx: RuleContext,
    discard: tuple[CardId, ...],
    *,
    source_skill: SkillId | None = None,
) -> None:
    await ctx._engine.move_cards(
        discard,
        DECK,
        reason="弃牌堆洗回牌堆",
        actor=None,
        source_skill=source_skill,
        placement="append",
    )


async def draw_with_recycle(
    ctx: RuleContext,
    player: PlayerId,
    count: int,
    *,
    reason: str,
    source_skill: SkillId | None = None,
) -> tuple[CardId, ...]:
    """Draw from the top, recycling the discard pile when the draw pile is short."""

    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        msg = f"cannot draw {count!r} cards"
        raise RuleViolation(msg)
    if player not in ctx._engine.state.players:
        msg = f"unknown player {player!r}"
        raise RuleViolation(msg)
    engine = ctx._engine
    deck = engine.state.cards_in(DECK)
    discard = engine.state.cards_in(DISCARD)
    if len(deck) < count:
        if len(deck) + len(discard) < count:
            msg = "not enough cards in draw and discard piles"
            raise RuleViolation(msg)
        if discard:
            await move_to_recycled_deck(ctx, discard, source_skill=source_skill)
        await engine.shuffle_zone(DECK, reason="牌堆不足时重洗弃牌堆")
    return await engine.draw_cards(player, count, reason=reason, source_skill=source_skill)


async def ensure_deck_has_card(ctx: RuleContext, *, source_skill: SkillId | None = None) -> None:
    """Recycle discards if needed so the top of the deck exists."""

    engine = ctx._engine
    if engine.state.cards_in(DECK):
        return
    discard = engine.state.cards_in(DISCARD)
    if not discard:
        msg = "both draw pile and discard pile are empty"
        raise RuleViolation(msg)
    await move_to_recycled_deck(ctx, discard, source_skill=source_skill)
    await engine.shuffle_zone(DECK, reason="牌堆为空时重洗弃牌堆")
