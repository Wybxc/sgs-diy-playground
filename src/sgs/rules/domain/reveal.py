"""Domain operation for publicly revealing a card held in a player's hand.

Revealing does not move the card: it stays in the owner's hand, while a public
``card_revealed`` event records which physical card was shown and why. This is
a narrow trusted-rule primitive, not a formal reveal-zone or information-flow
contract.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.engine.state import Card

from .cards import describe
from .context_profiles import settlement_is_closed
from .errors import RuleViolation

if TYPE_CHECKING:
    from .context import RuleContext


async def reveal_hand_card(
    ctx: RuleContext,
    player: PlayerId,
    card: CardId,
    *,
    reason: str,
    source_skill: SkillId | None = None,
    actor: PlayerId | None = None,
) -> Card:
    """Dispatch a public ``card_revealed`` fact for one held hand card.

    ``player`` is the holder and ``actor`` is the player performing the reveal;
    omitting ``actor`` means the holder reveals their own card.
    """

    if not isinstance(reason, str) or not reason.strip():
        msg = "revealing a hand card needs a non-empty reason"
        raise ValueError(msg)
    engine = ctx._engine
    state = engine.state
    if settlement_is_closed(engine):
        msg = "reveal settlement is closed after game termination"
        raise RuleViolation(msg)
    if player not in state.players:
        msg = f"unknown player {player!r} cannot reveal a hand card"
        raise RuleViolation(msg)
    if not state.players[player].alive:
        msg = f"dead player {player!r} cannot reveal a hand card"
        raise RuleViolation(msg)
    revealer = player if actor is None else actor
    if revealer not in state.players:
        msg = f"unknown player {revealer!r} cannot reveal a hand card"
        raise RuleViolation(msg)
    if not state.players[revealer].alive:
        msg = f"dead player {revealer!r} cannot reveal a hand card"
        raise RuleViolation(msg)
    if isinstance(card, bool) or not isinstance(card, int) or card not in state.cards:
        msg = f"unknown card {card!r}"
        raise RuleViolation(msg)
    if card not in state.hand(player):
        msg = "only a card held in the revealing player's hand can be revealed"
        raise RuleViolation(msg)
    held = state.cards[card]
    if revealer == player:
        summary = f"{state.players[player].name} 展示了{describe(held)}"
    else:
        holder_name = state.players[player].name
        summary = f"{state.players[revealer].name} 展示了{holder_name}的手牌{describe(held)}"
    await engine.dispatch(
        "card_revealed",
        actor=revealer,
        targets=(player,),
        source_card=card,
        source_skill=source_skill,
        summary=summary,
        payload={
            "player": int(player),
            "card": int(card),
            "name": held.name,
            "suit": held.suit,
            "rank": held.rank,
            "reason": reason,
        },
    )
    return held


__all__ = ["reveal_hand_card"]
