"""Typed domain effects for persistent rule-state bookkeeping."""

from __future__ import annotations

from dataclasses import dataclass, field

from sgs.contracts.ids import CardEffectId, CardUseId, PlayerId
from sgs.effects import Effect

from .ruleeffects import RuleEffect, RuleEffectEvent, RuleEffectUntil, RuleModifier


def _new_origin() -> object:
    return object()


@dataclass(frozen=True, slots=True)
class ApplyRuleEffect(Effect[RuleEffect]):
    """Request one persistent rule effect with independent identity."""

    source: str
    subject: PlayerId
    modifier: RuleModifier
    correlation_use: CardUseId | None
    correlation_effect: CardEffectId | None
    until: tuple[RuleEffectUntil, ...]
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class RevokeRuleEffect(Effect[None]):
    """Request revocation of one active persistent rule effect."""

    effect: RuleEffect
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class SignalRuleEventEffect(Effect[tuple[RuleEffect, ...]]):
    """Request one semantic milestone for matching persistent effects."""

    event: RuleEffectEvent
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


__all__ = ["ApplyRuleEffect", "RevokeRuleEffect", "SignalRuleEventEffect"]
