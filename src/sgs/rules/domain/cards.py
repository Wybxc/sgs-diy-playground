"""Read-only card presentation and suit helpers shared by rules and generals."""

from __future__ import annotations

from enum import StrEnum

from sgs.engine.state import Card


class Suit(StrEnum):
    SPADE = "spade"
    HEART = "heart"
    CLUB = "club"
    DIAMOND = "diamond"


RED_SUITS = frozenset({Suit.HEART, Suit.DIAMOND})
SUIT_SYMBOLS: dict[str, str] = {
    Suit.SPADE.value: "♠",
    Suit.HEART.value: "♥",
    Suit.CLUB.value: "♣",
    Suit.DIAMOND.value: "♦",
}


def is_red(card: Card) -> bool:
    """Whether a physical card has a red suit under the standard card colours."""

    return card.suit in RED_SUITS


def describe(card: Card) -> str:
    """Human-readable suit/rank label used in public option descriptions."""

    return f"「{card.name}」{SUIT_SYMBOLS[card.suit]}{_rank_label(card.rank)}"


def _rank_label(rank: int) -> str:
    return {1: "A", 11: "J", 12: "Q", 13: "K"}.get(rank, str(rank))
