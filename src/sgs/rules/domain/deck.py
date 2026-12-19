"""Shared draw-pile refill and draw operations.

The refill order follows the selected historical baseline's general rule for
operating cards from the draw pile: when the draw pile is short but the draw
and discard piles together suffice, the discard cards are placed in random
order at the bottom of the draw pile without disturbing existing top cards;
an empty draw pile is refilled by shuffling the discard pile. If both piles
together are insufficient, the operation immediately ends the game in a draw
through the shared absorbing terminal path without moving cards or inventing
a winner.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, NoReturn

from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.outcome import GameDraw

from .context_profiles import settlement_is_closed
from .errors import RuleViolation

if TYPE_CHECKING:
    from .context import RuleContext

DECK = ZoneRef(ZoneKind.DECK)
DISCARD = ZoneRef(ZoneKind.DISCARD)
DRAW_EVENT = "game.draw"


async def declare_match_draw(
    ctx: RuleContext,
    *,
    reason: str,
    requested_cards: int,
    available_cards: int,
    purpose: str,
) -> NoReturn:
    """Publish the public draw fact once and enter the absorbing terminal path."""

    engine = ctx._engine
    outcome = GameDraw(
        reason=reason,
        requested_cards=requested_cards,
        available_cards=available_cards,
        purpose=purpose,
    )
    await engine.dispatch(
        DRAW_EVENT,
        actor=None,
        targets=(),
        summary=f"game draw: {reason}",
        payload={
            "reason": outcome.reason,
            "requested_cards": outcome.requested_cards,
            "available_cards": outcome.available_cards,
            "purpose": outcome.purpose,
        },
    )
    await engine.terminate_effect(outcome)
    msg = "draw terminal did not stop rule execution"
    raise RuntimeError(msg)


async def move_to_recycled_deck(
    ctx: RuleContext,
    discard: tuple[CardId, ...],
    *,
    source_skill: SkillId | None = None,
) -> None:
    if settlement_is_closed(ctx._engine):
        msg = "draw-pile settlement is closed after game termination"
        raise RuleViolation(msg)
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
    """Draw from the top, refilling from the discard pile when the draw pile is short."""

    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        msg = f"cannot draw {count!r} cards"
        raise RuleViolation(msg)
    if settlement_is_closed(ctx._engine):
        msg = "draw settlement is closed after game termination"
        raise RuleViolation(msg)
    if player not in ctx._engine.state.players:
        msg = f"unknown player {player!r}"
        raise RuleViolation(msg)
    if not ctx._engine.state.players[player].alive:
        msg = f"dead player {player} cannot draw cards"
        raise RuleViolation(msg)
    if count == 0:
        return ()
    await ensure_draw_pile(
        ctx,
        count,
        reason=reason,
        source_skill=source_skill,
    )
    return await ctx._engine.draw_cards(
        player,
        count,
        reason=reason,
        source_skill=source_skill,
    )


def can_refill_draw_pile(state: GameState, count: int) -> bool:
    """Whether the draw and discard piles together can supply ``count`` cards."""

    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        return False
    if not isinstance(state, GameState):
        msg = "draw-pile availability needs a GameState"
        raise TypeError(msg)
    return (len(state.cards_in(DECK)) + len(state.cards_in(DISCARD))) >= count


async def ensure_draw_pile(
    ctx: RuleContext,
    count: int,
    *,
    reason: str,
    source_skill: SkillId | None = None,
) -> tuple[CardId, ...]:
    """Ensure ``count`` top cards exist and return that top slice read-only.

    Existing cards at the top of the draw pile keep their identity and order.
    Only when the draw pile is short is the whole discard pile shuffled and
    appended to the bottom of the draw pile (including the empty-draw-pile
    case). The returned ids are a snapshot for the caller to move or draw.
    """

    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        msg = f"cannot prepare {count!r} cards from the draw pile"
        raise RuleViolation(msg)
    engine = ctx._engine
    if settlement_is_closed(engine):
        msg = "draw-pile settlement is closed after game termination"
        raise RuleViolation(msg)
    state = engine.state
    deck = state.cards_in(DECK)
    if len(deck) < count:
        discard = state.cards_in(DISCARD)
        if len(deck) + len(discard) < count:
            await declare_match_draw(
                ctx,
                reason="draw_piles_insufficient",
                requested_cards=count,
                available_cards=len(deck) + len(discard),
                purpose=reason,
            )
        if discard:
            # Shuffle only the discard pile, then append it to the bottom so
            # existing draw-pile top cards are not disturbed.
            await engine.shuffle_zone(DISCARD, reason="牌堆不足时重洗弃牌堆")
            await move_to_recycled_deck(
                ctx,
                state.cards_in(DISCARD),
                source_skill=source_skill,
            )
    return state.cards_in(DECK)[:count]


async def ensure_deck_has_card(ctx: RuleContext, *, source_skill: SkillId | None = None) -> None:
    """Refill from discard if needed so the top of the draw pile exists."""

    engine = ctx._engine
    if settlement_is_closed(engine):
        msg = "draw-pile settlement is closed after game termination"
        raise RuleViolation(msg)
    if engine.state.cards_in(DECK):
        return
    discard = engine.state.cards_in(DISCARD)
    if not discard:
        await declare_match_draw(
            ctx,
            reason="draw_piles_insufficient",
            requested_cards=1,
            available_cards=0,
            purpose="judgment needs a draw-pile card",
        )
    await ensure_draw_pile(
        ctx,
        1,
        reason="judgment needs a draw-pile card",
        source_skill=source_skill,
    )
