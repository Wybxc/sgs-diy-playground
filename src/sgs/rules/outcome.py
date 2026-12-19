"""Rule-independent terminal outcomes that carry no winning side."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class GameDraw:
    """One absorbing normal terminal outcome required by the selected rule set.

    The draw stores only public operational facts: why the game ended, how
    many cards the draw-pile operation required, and how many were available
    from the draw and discard piles together.
    """

    reason: str
    requested_cards: int
    available_cards: int
    purpose: str

    def __post_init__(self) -> None:
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValueError("game draw needs a non-empty reason")
        if not isinstance(self.purpose, str) or not self.purpose.strip():
            raise ValueError("game draw needs a non-empty purpose")
        for label, value in (
            ("requested_cards", self.requested_cards),
            ("available_cards", self.available_cards),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"game draw {label} must be a non-negative integer")


__all__ = ["GameDraw"]
