from __future__ import annotations

from collections import Counter

from sgs.contracts.cards import CardKind
from sgs.contracts.ids import CardId
from sgs.engine.state import Card, Suit

from .constants import EVADE, INSIGHT, MEND, STRIKE

SUIT_SYMBOLS = {"spade": "♠", "heart": "♥", "club": "♣", "diamond": "♦"}
RED_SUITS = frozenset({"heart", "diamond"})

# Real faces from the standard 108-card pack. Each tuple is one physical copy;
# repeated tuples are distinct physical cards with the same printed face.
STANDARD_FOUR_CARD_COPIES: tuple[tuple[str, Suit, int], ...] = (
    # 杀: 30 copies
    (STRIKE, "heart", 10),
    (STRIKE, "heart", 10),
    (STRIKE, "heart", 11),
    (STRIKE, "spade", 7),
    (STRIKE, "spade", 8),
    (STRIKE, "spade", 8),
    (STRIKE, "spade", 9),
    (STRIKE, "spade", 9),
    (STRIKE, "spade", 10),
    (STRIKE, "spade", 10),
    (STRIKE, "diamond", 6),
    (STRIKE, "diamond", 7),
    (STRIKE, "diamond", 8),
    (STRIKE, "diamond", 9),
    (STRIKE, "diamond", 10),
    (STRIKE, "diamond", 13),
    (STRIKE, "club", 2),
    (STRIKE, "club", 3),
    (STRIKE, "club", 4),
    (STRIKE, "club", 5),
    (STRIKE, "club", 6),
    (STRIKE, "club", 7),
    (STRIKE, "club", 8),
    (STRIKE, "club", 8),
    (STRIKE, "club", 9),
    (STRIKE, "club", 9),
    (STRIKE, "club", 10),
    (STRIKE, "club", 10),
    (STRIKE, "club", 11),
    (STRIKE, "club", 11),
    # 闪: 15 copies
    (EVADE, "heart", 2),
    (EVADE, "heart", 2),
    (EVADE, "heart", 13),
    (EVADE, "diamond", 2),
    (EVADE, "diamond", 2),
    (EVADE, "diamond", 3),
    (EVADE, "diamond", 4),
    (EVADE, "diamond", 5),
    (EVADE, "diamond", 6),
    (EVADE, "diamond", 7),
    (EVADE, "diamond", 8),
    (EVADE, "diamond", 9),
    (EVADE, "diamond", 10),
    (EVADE, "diamond", 11),
    (EVADE, "diamond", 11),
    # 桃: 8 copies
    (MEND, "heart", 3),
    (MEND, "heart", 4),
    (MEND, "heart", 6),
    (MEND, "heart", 7),
    (MEND, "heart", 8),
    (MEND, "heart", 9),
    (MEND, "heart", 12),
    (MEND, "diamond", 12),
    # 无中生有: 4 copies
    (INSIGHT, "heart", 7),
    (INSIGHT, "heart", 8),
    (INSIGHT, "heart", 9),
    (INSIGHT, "heart", 11),
)

_EXPECTED_COUNTS = {STRIKE: 30, EVADE: 15, MEND: 8, INSIGHT: 4}
_CARD_KINDS = {
    STRIKE: CardKind.BASIC,
    EVADE: CardKind.BASIC,
    MEND: CardKind.BASIC,
    INSIGHT: CardKind.TRICK,
}


def _validate_catalogue() -> None:
    counts = Counter(name for name, _, _ in STANDARD_FOUR_CARD_COPIES)
    if dict(counts) != _EXPECTED_COUNTS:
        msg = f"fixture card catalogue does not match standard counts: {dict(counts)}"
        raise RuntimeError(msg)
    if len(STANDARD_FOUR_CARD_COPIES) != 57:
        raise RuntimeError("fixture catalogue must contain exactly 57 physical cards")


_validate_catalogue()


def red_suits() -> frozenset[str]:
    return RED_SUITS


def describe(card: Card) -> str:
    """Compatibility alias for the domain card presentation helper."""

    from sgs.rules.domain.cards import describe as domain_describe

    return domain_describe(card)


def _rank_label(rank: int) -> str:
    return {1: "A", 11: "J", 12: "Q", 13: "K"}.get(rank, str(rank))


def fixture_deck() -> tuple[Card, ...]:
    """All 57 real copies of the four implemented fixture card names, shuffled later."""

    # Interleave copies deterministically so the unshuffled order has no long runs.
    queues: dict[str, list[tuple[str, Suit, int]]] = {}
    for name in (STRIKE, EVADE, MEND, INSIGHT):
        queues[name] = [spec for spec in STANDARD_FOUR_CARD_COPIES if spec[0] == name]
    ordered: list[tuple[str, Suit, int]] = []
    while any(queues.values()):
        for name in (STRIKE, EVADE, MEND, INSIGHT):
            if queues[name]:
                ordered.append(queues[name].pop())
    return tuple(
        Card(
            id=CardId(index + 1),
            name=name,
            suit=suit,
            rank=rank,
            kind=_CARD_KINDS[name],
        )
        for index, (name, suit, rank) in enumerate(ordered)
    )


def card_from_spec(card_id: int, name: str, suit: Suit, rank: int, occurrence: int = 1) -> Card:
    """Build a physical card after checking that its printed face is real.

    ``occurrence`` distinguishes physical copies when a face exists more than once.
    """

    available = STANDARD_FOUR_CARD_COPIES.count((name, suit, rank))
    if not 1 <= occurrence <= available:
        msg = f"{name} {SUIT_SYMBOLS[suit]}{_rank_label(rank)} is not a standard fixture card"
        raise ValueError(msg)
    return Card(CardId(card_id), name, suit, rank, _CARD_KINDS[name])
