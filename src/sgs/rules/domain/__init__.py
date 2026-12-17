"""Three-Kingdoms-Kill domain operations for trusted rule and general authors."""

from .cards import RED_SUITS, SUIT_SYMBOLS, Suit, describe, is_red
from .context import RuleContext
from .damage import (
    Damage,
    DamageEditor,
    DamageNature,
    DamageOutcome,
    DamageProposal,
    DamageTiming,
    DamageWindow,
)
from .errors import InvocationClosedError, RuleViolation
from .skill import SkillContext
from .view import ViewContext

__all__ = [
    "RED_SUITS",
    "SUIT_SYMBOLS",
    "Damage",
    "DamageEditor",
    "DamageNature",
    "DamageOutcome",
    "DamageProposal",
    "DamageTiming",
    "DamageWindow",
    "InvocationClosedError",
    "RuleContext",
    "RuleViolation",
    "SkillContext",
    "Suit",
    "ViewContext",
    "describe",
    "is_red",
]
