"""Three-Kingdoms-Kill domain operations for trusted rule and general authors."""

from .actions import (
    Action,
    ActionOption,
    BoundAction,
    DealDamage,
    DiscardHandCards,
    DiscardSelectedCards,
    DrawCards,
    Judge,
    RecoverHealth,
    option,
)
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
from .patterns import DAMAGE_AFTER, DAMAGE_BEFORE, EventPattern
from .player import BoundPlayer, PlayerRef
from .recovery import RecoveryOutcome
from .skill import ReadOnlySkillContext, SkillContext

__all__ = [
    "DAMAGE_AFTER",
    "DAMAGE_BEFORE",
    "RED_SUITS",
    "SUIT_SYMBOLS",
    "Action",
    "ActionOption",
    "BoundAction",
    "BoundPlayer",
    "Damage",
    "DamageEditor",
    "DamageNature",
    "DamageOutcome",
    "DamageProposal",
    "DamageTiming",
    "DamageWindow",
    "DealDamage",
    "DiscardHandCards",
    "DiscardSelectedCards",
    "DrawCards",
    "EventPattern",
    "InvocationClosedError",
    "Judge",
    "PlayerRef",
    "ReadOnlySkillContext",
    "RecoverHealth",
    "RecoveryOutcome",
    "RuleContext",
    "RuleViolation",
    "SkillContext",
    "Suit",
    "describe",
    "is_red",
    "option",
]
