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
from .cardplay import (
    CARD_COMMITTED_EVENT,
    CardOperation,
    CommitCard,
    CommittedCard,
    LogicalCard,
)
from .cardrequest import (
    CardRequest,
    CardResponseOffer,
    ResponseOffer,
    ResponseOutcome,
    ResponseStatus,
    request_card,
    request_response,
)
from .cards import RED_SUITS, SUIT_SYMBOLS, Suit, describe, is_red
from .carduse import CardEffect, CardUse, CardUseLedger, CardUseSettlement, settle_card_use
from .context import RuleContext
from .damage import (
    Damage,
    DamageEditor,
    DamageNature,
    DamageOutcome,
    DamageProposal,
    DamageResolver,
    DamageTiming,
    DamageWindow,
)
from .dying import DyingOutcome, DyingRescue, DyingResolver
from .errors import InvocationClosedError, RuleViolation
from .patterns import DAMAGE_AFTER, DAMAGE_BEFORE, EventPattern
from .player import BoundPlayer, PlayerRef
from .recovery import RecoveryOutcome
from .resolution import Resolution, ResolutionLedger, resolution_ledger
from .reveal import reveal_hand_card
from .rulequery import BASE_ATTACK_RANGE, RuleQuery, RuleQueryProvider
from .selection import (
    AtLeast,
    AtMost,
    Between,
    Cardinality,
    Exactly,
    SameBy,
    SelectionSpec,
    select,
    select_cards,
)
from .skill import ReadOnlySkillContext, SkillContext

__all__ = [
    "BASE_ATTACK_RANGE",
    "CARD_COMMITTED_EVENT",
    "DAMAGE_AFTER",
    "DAMAGE_BEFORE",
    "RED_SUITS",
    "SUIT_SYMBOLS",
    "Action",
    "ActionOption",
    "AtLeast",
    "AtMost",
    "Between",
    "BoundAction",
    "BoundPlayer",
    "CardEffect",
    "CardOperation",
    "CardRequest",
    "CardResponseOffer",
    "CardUse",
    "CardUseLedger",
    "CardUseSettlement",
    "Cardinality",
    "CommitCard",
    "CommittedCard",
    "Damage",
    "DamageEditor",
    "DamageNature",
    "DamageOutcome",
    "DamageProposal",
    "DamageResolver",
    "DamageTiming",
    "DamageWindow",
    "DealDamage",
    "DiscardHandCards",
    "DiscardSelectedCards",
    "DrawCards",
    "DyingOutcome",
    "DyingRescue",
    "DyingResolver",
    "EventPattern",
    "Exactly",
    "InvocationClosedError",
    "Judge",
    "LogicalCard",
    "PlayerRef",
    "ReadOnlySkillContext",
    "RecoverHealth",
    "RecoveryOutcome",
    "Resolution",
    "ResolutionLedger",
    "ResponseOffer",
    "ResponseOutcome",
    "ResponseStatus",
    "RuleContext",
    "RuleQuery",
    "RuleQueryProvider",
    "RuleViolation",
    "SameBy",
    "SelectionSpec",
    "SkillContext",
    "Suit",
    "describe",
    "is_red",
    "option",
    "request_card",
    "request_response",
    "resolution_ledger",
    "reveal_hand_card",
    "select",
    "select_cards",
    "settle_card_use",
]
