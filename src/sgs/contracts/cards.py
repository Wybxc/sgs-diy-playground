"""Public immutable card metadata shared by engine, rules and observations."""

from __future__ import annotations

from enum import StrEnum


class CardKind(StrEnum):
    """Printed broad card category, separate from an effective converted face."""

    BASIC = "basic"
    TRICK = "trick"
    EQUIPMENT = "equipment"


__all__ = ["CardKind"]
