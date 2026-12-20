"""Read-only card presentation and suit helpers shared by rules and generals."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import overload

from sgs.engine.state import Card
from sgs.engine.state import Suit as PhysicalSuit


class CardColor(StrEnum):
    """Logical card colour, independent from a possibly unknown concrete suit."""

    RED = "red"
    BLACK = "black"


@dataclass(frozen=True, slots=True)
class CardFace:
    """Effective logical face, separate from the physical cards that pay for it.

    ``None`` in an attribute means that the face has no such attribute when
    its corresponding flag is true. A false flag means the rule source has
    not defined that attribute yet; callers must not infer it.

    Colour is tracked separately because a virtual card built from multiple
    same-colour materials has that colour but no suit. A known suit always
    determines colour; a supplied explicit colour must agree with a known
    suit. ``color_resolved`` is normalized to a bool by ``__post_init__``.
    """

    name: str
    suit: PhysicalSuit | None = None
    rank: int | None = None
    suit_resolved: bool = True
    rank_resolved: bool = True
    color: CardColor | None = None
    color_resolved: bool | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("a card face needs a non-empty name")
        if self.suit is not None and self.suit not in {"spade", "heart", "club", "diamond"}:
            raise ValueError("a defined card-face suit must be a standard suit")
        if not isinstance(self.suit_resolved, bool) or not isinstance(self.rank_resolved, bool):
            raise ValueError("card-face resolution flags must be bool values")
        if not self.suit_resolved and self.suit is not None:
            raise ValueError("an unresolved card-face suit cannot carry a value")
        if not self.rank_resolved and self.rank is not None:
            raise ValueError("an unresolved card-face rank cannot carry a value")
        if self.rank is not None and (
            isinstance(self.rank, bool)
            or not isinstance(self.rank, int)
            or not 1 <= self.rank <= 13
        ):
            raise ValueError("a defined card-face rank must be between 1 and 13")
        if self.color is not None and not isinstance(self.color, CardColor):
            raise ValueError("a defined card-face color must be CardColor")
        if self.suit is not None:
            inferred = CardColor.RED if self.suit in {"heart", "diamond"} else CardColor.BLACK
            if self.color is not None and self.color is not inferred:
                raise ValueError("card-face color conflicts with its defined suit")
            if self.color_resolved is False:
                raise ValueError("a defined card-face suit cannot have unresolved color")
            color = inferred
            color_resolved = True
        else:
            color = self.color
            if self.color_resolved is None:
                color_resolved = color is not None or self.suit_resolved
            else:
                color_resolved = self.color_resolved
            if not color_resolved and color is not None:
                raise ValueError("an unresolved card-face color cannot carry a value")
        if self.color_resolved is not None and self.color_resolved != color_resolved:
            raise ValueError("card-face color resolution conflicts with its color and suit")
        object.__setattr__(self, "color", color)
        object.__setattr__(self, "color_resolved", color_resolved)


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


@overload
def is_red(card: Card) -> bool: ...


@overload
def is_red(card: CardFace) -> bool | None: ...


def is_red(card: Card | CardFace) -> bool | None:
    """Return red/other for known faces, or ``None`` when suit is unresolved."""

    if isinstance(card, CardFace):
        if card.color_resolved is False:
            return None
        return card.color is CardColor.RED
    return card.suit in RED_SUITS


@overload
def is_black(card: Card) -> bool: ...


@overload
def is_black(card: CardFace) -> bool | None: ...


def is_black(card: Card | CardFace) -> bool | None:
    """Return black/other for known faces, or ``None`` when colour is unresolved."""

    if isinstance(card, CardFace):
        if card.color_resolved is False:
            return None
        return card.color is CardColor.BLACK
    return card.suit in {"spade", "club"}


def describe(card: Card) -> str:
    """Human-readable suit/rank label used in public option descriptions."""

    return f"「{card.name}」{SUIT_SYMBOLS[card.suit]}{_rank_label(card.rank)}"


def _rank_label(rank: int) -> str:
    return {1: "A", 11: "J", 12: "Q", 13: "K"}.get(rank, str(rank))
