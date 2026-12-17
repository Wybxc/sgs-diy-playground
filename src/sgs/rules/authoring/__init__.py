"""Public authoring facade for the currently implemented subset.

Only implemented interfaces are exported. Names from the unified DSL draft
(PlayerRef, Selector, EventPattern, confirm, RuleQuery, ...) are intentionally
absent until real, tested implementations exist; see docs/proposals for design.
"""

from sgs.rules.domain import (
    Action,
    ActionOption,
    BoundAction,
    BoundPlayer,
    Damage,
    DamageEditor,
    DamageNature,
    DamageOutcome,
    DamageProposal,
    DamageTiming,
    DealDamage,
    DiscardHandCards,
    DrawCards,
    InvocationClosedError,
    Judge,
    PlayerRef,
    RuleContext,
    RuleViolation,
    SkillContext,
    option,
)
from sgs.rules.sdk import (
    ActiveOffer,
    General,
    ModifierOp,
    ModifierSpec,
    active_execute,
    active_offers,
    modifier,
    trigger,
    view_as,
)

__all__ = [
    "Action",
    "ActionOption",
    "ActiveOffer",
    "BoundAction",
    "BoundPlayer",
    "Damage",
    "DamageEditor",
    "DamageNature",
    "DamageOutcome",
    "DamageProposal",
    "DamageTiming",
    "DealDamage",
    "DiscardHandCards",
    "DrawCards",
    "General",
    "InvocationClosedError",
    "Judge",
    "ModifierOp",
    "ModifierSpec",
    "PlayerRef",
    "RuleContext",
    "RuleViolation",
    "SkillContext",
    "active_execute",
    "active_offers",
    "modifier",
    "option",
    "trigger",
    "view_as",
]
