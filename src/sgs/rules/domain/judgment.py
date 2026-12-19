"""Judgment domain operation (fixture profile, not a frozen official rule set)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sgs.contracts.ids import PlayerId, SkillId
from sgs.engine.state import Card, ZoneKind, ZoneRef

from .cards import describe
from .context_profiles import settlement_is_closed
from .deck import DECK, DISCARD, ensure_deck_has_card
from .errors import RuleViolation

if TYPE_CHECKING:
    from .context import RuleContext

PROCESSING = ZoneRef(ZoneKind.PROCESSING)


async def perform_judgment(
    ctx: RuleContext,
    player: PlayerId,
    *,
    reason: str,
    source_skill: SkillId | None = None,
) -> Card:
    """Reveal the top card as a judgment, announce it, then discard it."""

    engine = ctx._engine
    state = engine.state
    if settlement_is_closed(engine):
        msg = "judgment settlement is closed after game termination"
        raise RuleViolation(msg)
    with ctx.resolutions.frame("judgment"):
        await ensure_deck_has_card(ctx, source_skill=source_skill)
        card_id = state.cards_in(DECK)[0]
        card = state.cards[card_id]
        await engine.move_cards(
            (card_id,),
            PROCESSING,
            reason=f"判定：{reason}",
            actor=player,
            source_skill=source_skill,
            placement="append",
        )
        if settlement_is_closed(engine):
            return card
        await engine.dispatch(
            "judgment",
            actor=player,
            targets=(player,),
            source_card=card_id,
            source_skill=source_skill,
            summary=f"{reason} 判定，结果为{describe(card)}",
            payload={
                "player": int(player),
                "reason": reason,
                "card": int(card_id),
                "name": card.name,
                "suit": card.suit,
                "rank": card.rank,
                "heart": card.suit == "heart",
            },
        )
        if settlement_is_closed(engine):
            return card
        await engine.move_cards(
            (card_id,),
            DISCARD,
            reason="判定牌进入弃牌堆",
            actor=None,
            source_skill=source_skill,
            placement="append",
        )
        return card
