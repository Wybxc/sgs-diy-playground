"""Three-Kingdoms-Kill domain operations for trusted rule and general authors."""

from .cards import RED_SUITS, SUIT_SYMBOLS, Suit, describe, is_red
from .context import RuleContext
from .damage import (
    Damage,
    DamageDraft,
    DamageNature,
    DamageOutcome,
    DamageTiming,
    DamageWindow,
)
from .errors import RuleViolation
from .view import ViewContext

__all__ = [
    "RED_SUITS",
    "SUIT_SYMBOLS",
    "Damage",
    "DamageDraft",
    "DamageNature",
    "DamageOutcome",
    "DamageTiming",
    "DamageWindow",
    "RuleContext",
    "RuleViolation",
    "Suit",
    "ViewContext",
    "describe",
    "is_red",
]
