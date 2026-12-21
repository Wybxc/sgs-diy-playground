"""Typed domain effects for persistent rule-state bookkeeping."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sgs.contracts.ids import CardEffectId, CardUseId, InvocationId, PlayerId, SkillId
from sgs.effects import Effect

from .carduserequest import CardUseExecution, GeneratedCardUseExecution, UseCardRequest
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
class GrantTemporarySkillEffect(Effect[int]):
    """Grant one real skill instance and register its three-phase expiration."""

    player: PlayerId
    skill: SkillId
    source: str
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


@dataclass(frozen=True, slots=True)
class UseCardEffect(Effect[CardUseExecution[Any] | GeneratedCardUseExecution[Any]]):
    """Request one complete logical-card use from the selected rule packet."""

    request: UseCardRequest
    invocation_id: InvocationId | None
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


__all__ = [
    "ApplyRuleEffect",
    "GrantTemporarySkillEffect",
    "RevokeRuleEffect",
    "SignalRuleEventEffect",
    "UseCardEffect",
]
