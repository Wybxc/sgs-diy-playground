"""Judgment domain operation (fixture profile, not a frozen official rule set)."""

from __future__ import annotations

from dataclasses import dataclass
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


@dataclass(frozen=True, slots=True)
class JudgmentResult:
    """Observed judgment card and whether it was actually revealed."""

    card: Card | None
    revealed: bool


async def perform_judgment_result(
    ctx: RuleContext,
    player: PlayerId,
    *,
    reason: str,
    source_skill: SkillId | None = None,
    discard_result: bool = True,
) -> JudgmentResult:
    """Run the judgment operation and distinguish refill closure from reveal."""

    engine = ctx._engine
    state = engine.state
    if settlement_is_closed(engine):
        msg = "judgment settlement is closed after game termination"
        raise RuleViolation(msg)
    if player not in state.players or not state.players[player].alive:
        msg = f"cannot perform judgment for unavailable player {player!r}"
        raise RuleViolation(msg)
    with ctx._resolution_ledger().frame("judgment"):
        await ensure_deck_has_card(ctx, source_skill=source_skill)
        deck = state.cards_in(DECK)
        if not deck:
            msg = "judgment requires a draw-pile card after refill"
            raise RuleViolation(msg)
        card_id = deck[0]
        card = state.cards[card_id]
        await engine.move_cards(
            (card_id,),
            PROCESSING,
            reason=f"判定：{reason}",
            actor=player,
            source_skill=source_skill,
            placement="append",
        )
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
        if discard_result and state.location_of(card_id) == PROCESSING:
            await engine.move_cards(
                (card_id,),
                DISCARD,
                reason="判定牌进入弃牌堆",
                actor=None,
                source_skill=source_skill,
                placement="append",
            )
        return JudgmentResult(card, True)


async def perform_judgment(
    ctx: RuleContext,
    player: PlayerId,
    *,
    reason: str,
    source_skill: SkillId | None = None,
    discard_result: bool = True,
) -> Card:
    """Reveal the top card as a judgment, announce it, then discard it."""

    result = await perform_judgment_result(
        ctx,
        player,
        reason=reason,
        source_skill=source_skill,
        discard_result=discard_result,
    )
    if result.card is None:
        msg = "judgment ended before a card could be determined"
        raise RuleViolation(msg)
    return result.card
