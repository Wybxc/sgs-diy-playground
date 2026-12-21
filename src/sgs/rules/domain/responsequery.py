"""Typed, read-only context and composition for response permission queries.

The rule-side query answers whether a candidate responder may take a response
window at all. It is deliberately separate from numeric response requirements
such as the number of consecutive Evades: a prohibition is not a count of zero.
Contributions carry an explicit source and deterministic ordering key; later
contributions in ``(layer, priority, seat, instance, source)`` order are
recorded for attribution, but an active ``FORBID`` contribution outranks an
affirmative ``PERMIT`` contribution, matching the historical conflict
principle that denial takes precedence over affirmation. These are original
development-profile mechanics, not a frozen historical arbitration rule.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from sgs.contracts.ids import CardEffectId, CardUseId, PlayerId, SkillId

if TYPE_CHECKING:
    from .cardplay import CardOperation


class ResponsePurpose(StrEnum):
    """Why a response card is being requested, used by context-aware offers."""

    OTHER = "other"
    EVADE = "evade"
    NULLIFY = "nullify"
    SLASH_PLAY = "slash_play"
    SLASH_USE = "slash_use"
    DYING_RESCUE = "dying_rescue"


@dataclass(frozen=True, slots=True)
class PublicActorState:
    """Public, immutable facts about one actor needed by response queries."""

    id: PlayerId
    health: int
    max_health: int
    alive: bool
    hand_count: int | None = None

    def __post_init__(self) -> None:
        if isinstance(self.id, bool) or not isinstance(self.id, int) or self.id <= 0:
            msg = f"invalid public actor id {self.id!r}"
            raise ValueError(msg)
        for label, value in (("health", self.health), ("max_health", self.max_health)):
            if isinstance(value, bool) or not isinstance(value, int):
                msg = f"public actor {label} must be an integer"
                raise ValueError(msg)
        if not isinstance(self.alive, bool):
            msg = "public actor alive must be a bool"
            raise ValueError(msg)
        if self.hand_count is not None and (
            isinstance(self.hand_count, bool)
            or not isinstance(self.hand_count, int)
            or self.hand_count < 0
        ):
            msg = "public actor hand_count must be a non-negative integer or None"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class ResponseQuery:
    """One read-only response-permission question over public game context."""

    responder: PublicActorState
    source: PublicActorState | None
    target: PublicActorState | None
    purpose: ResponsePurpose
    operation: CardOperation
    names: frozenset[str]
    card_use: CardUseId | None = None
    card_effect: CardEffectId | None = None
    source_skill: SkillId | None = None
    source_instance: int | None = None

    def __post_init__(self) -> None:
        from .cardplay import CardOperation

        for label, actor in (
            ("responder", self.responder),
            ("source", self.source),
            ("target", self.target),
        ):
            if actor is not None and not isinstance(actor, PublicActorState):
                msg = f"response query {label} must be a PublicActorState or None"
                raise TypeError(msg)
        if self.responder is None:
            msg = "response query needs a responder"
            raise ValueError(msg)
        if not isinstance(self.purpose, ResponsePurpose):
            msg = f"unknown response query purpose {self.purpose!r}"
            raise ValueError(msg)
        if not isinstance(self.operation, CardOperation):
            msg = f"unknown response query operation {self.operation!r}"
            raise ValueError(msg)
        if (
            not isinstance(self.names, frozenset)
            or not self.names
            or any(not isinstance(name, str) or not name.strip() for name in self.names)
        ):
            msg = "response query names must be a non-empty frozenset of card names"
            raise ValueError(msg)
        for label, value in (
            ("card use", self.card_use),
            ("card effect", self.card_effect),
            ("source instance", self.source_instance),
        ):
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, int) or value <= 0
            ):
                msg = f"response query {label} must be a positive integer or None"
                raise ValueError(msg)
        if self.source_skill is not None and (
            not isinstance(self.source_skill, str) or not self.source_skill.strip()
        ):
            msg = "response query source_skill must be a non-empty string or None"
            raise ValueError(msg)


class ResponseRuleOp(StrEnum):
    """A typed response-permission contribution."""

    FORBID = "forbid"
    PERMIT = "permit"


@dataclass(frozen=True, slots=True)
class ResponseContribution:
    """One source-attributed response rule applied in deterministic order."""

    source: str
    op: ResponseRuleOp
    layer: int = 0
    priority: int = 0
    seat: int = 0
    instance: int = 0
    reason: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.source, str) or not self.source.strip():
            msg = "response contribution needs a non-empty source"
            raise ValueError(msg)
        if not isinstance(self.op, ResponseRuleOp):
            msg = f"unknown response contribution operation {self.op!r}"
            raise ValueError(msg)
        for label, value in (
            ("layer", self.layer),
            ("priority", self.priority),
            ("seat", self.seat),
            ("instance", self.instance),
        ):
            if isinstance(value, bool) or not isinstance(value, int):
                msg = f"response contribution {label} must be an integer"
                raise ValueError(msg)
        if not isinstance(self.reason, str):
            msg = "response contribution reason must be a string"
            raise ValueError(msg)

    @property
    def order_key(self) -> tuple[int, int, int, int, str]:
        return (self.layer, self.priority, self.seat, self.instance, self.source)


@dataclass(frozen=True, slots=True)
class ResponseQueryResult:
    """Final permission plus every applied contribution in settlement order."""

    allowed: bool
    contributions: tuple[ResponseContribution, ...] = ()

    @property
    def last_contribution(self) -> ResponseContribution | None:
        return self.contributions[-1] if self.contributions else None


def evaluate_response_rules(
    contributions: Iterable[ResponseContribution],
    *,
    base_allowed: bool = True,
) -> ResponseQueryResult:
    """Combine contributions with deterministic provenance and denial precedence."""

    items: list[ResponseContribution] = []
    for contribution in contributions:
        if not isinstance(contribution, ResponseContribution):
            msg = "response contribution must be a ResponseContribution"
            raise TypeError(msg)
        items.append(contribution)
    ordered = tuple(sorted(items, key=lambda item: item.order_key))
    forbidden = any(item.op is ResponseRuleOp.FORBID for item in ordered)
    permitted = any(item.op is ResponseRuleOp.PERMIT for item in ordered)
    return ResponseQueryResult(False if forbidden else permitted or base_allowed, ordered)


__all__ = [
    "PublicActorState",
    "ResponseContribution",
    "ResponsePurpose",
    "ResponseQuery",
    "ResponseQueryResult",
    "ResponseRuleOp",
    "evaluate_response_rules",
]
