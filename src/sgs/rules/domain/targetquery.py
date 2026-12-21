"""Typed read-only target-legality queries and deterministic contributions.

This answers whether a particular public actor may be chosen as a target for
one logical card use. It is a pure eligibility query: it does not decide a
player choice, request a random value, emit events or mutate state. A target
prohibition is therefore never represented as a numeric range or response
count of zero.

Contributions carry the stable source and deterministic order key
``(layer, priority, seat, instance, source)``. As with response permission,
an active ``FORBID`` outranks an affirmative ``PERMIT`` contribution. The
default is allowed when no contribution applies; full card-specific legality
(range, per-card limits and target count) remains with the selected card rule.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from sgs.contracts.ids import CardEffectId, CardUseId, PlayerId, SkillId

from .cardplay import CardOperation
from .responsequery import PublicActorState


class TargetPurpose(StrEnum):
    """Why a card is asking whether a player is a legal target."""

    CARD_USE = "card_use"
    CARD_EFFECT = "card_effect"


@dataclass(frozen=True, slots=True)
class TargetQuery:
    """One immutable target-permission question over public game context."""

    source: PublicActorState
    target: PublicActorState
    name: str
    operation: CardOperation
    purpose: TargetPurpose = TargetPurpose.CARD_USE
    card_use: CardUseId | None = None
    card_effect: CardEffectId | None = None
    source_skill: SkillId | None = None
    generated_by: str | None = None

    def __post_init__(self) -> None:
        for label, actor in (("source", self.source), ("target", self.target)):
            if not isinstance(actor, PublicActorState):
                msg = f"target query {label} must be a PublicActorState"
                raise TypeError(msg)
        if not isinstance(self.name, str) or not self.name.strip():
            msg = "target query needs a non-empty logical card name"
            raise ValueError(msg)
        if not isinstance(self.operation, CardOperation):
            msg = f"unknown target query operation {self.operation!r}"
            raise ValueError(msg)
        if not isinstance(self.purpose, TargetPurpose):
            msg = f"unknown target query purpose {self.purpose!r}"
            raise ValueError(msg)
        for label, value in (
            ("card use", self.card_use),
            ("card effect", self.card_effect),
        ):
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, int) or value <= 0
            ):
                msg = f"target query {label} must be a positive integer or None"
                raise ValueError(msg)
        if self.source_skill is not None and (
            not isinstance(self.source_skill, str) or not self.source_skill.strip()
        ):
            msg = "target query source_skill must be a non-empty string or None"
            raise ValueError(msg)
        if self.generated_by is not None and (
            not isinstance(self.generated_by, str) or not self.generated_by.strip()
        ):
            msg = "target query generated_by must be a non-empty string or None"
            raise ValueError(msg)


class TargetRuleOp(StrEnum):
    """A typed target-legality contribution."""

    FORBID = "forbid"
    PERMIT = "permit"


@dataclass(frozen=True, slots=True)
class TargetContribution:
    """One source-attributed target rule applied in deterministic order."""

    source: str
    op: TargetRuleOp
    layer: int = 0
    priority: int = 0
    seat: int = 0
    instance: int = 0
    reason: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.source, str) or not self.source.strip():
            msg = "target contribution needs a non-empty source"
            raise ValueError(msg)
        if not isinstance(self.op, TargetRuleOp):
            msg = f"unknown target contribution operation {self.op!r}"
            raise ValueError(msg)
        for label, value in (
            ("layer", self.layer),
            ("priority", self.priority),
            ("seat", self.seat),
            ("instance", self.instance),
        ):
            if isinstance(value, bool) or not isinstance(value, int):
                msg = f"target contribution {label} must be an integer"
                raise ValueError(msg)
        if not isinstance(self.reason, str):
            msg = "target contribution reason must be a string"
            raise ValueError(msg)

    @property
    def order_key(self) -> tuple[int, int, int, int, str]:
        return (self.layer, self.priority, self.seat, self.instance, self.source)


@dataclass(frozen=True, slots=True)
class TargetQueryResult:
    """Final target eligibility plus every applied contribution in order."""

    allowed: bool
    contributions: tuple[TargetContribution, ...] = ()

    @property
    def last_contribution(self) -> TargetContribution | None:
        return self.contributions[-1] if self.contributions else None


def evaluate_target_rules(
    contributions: Iterable[TargetContribution],
    *,
    base_allowed: bool = True,
) -> TargetQueryResult:
    """Combine target contributions with deterministic provenance and denial precedence."""

    items: list[TargetContribution] = []
    for contribution in contributions:
        if not isinstance(contribution, TargetContribution):
            msg = "target contribution must be a TargetContribution"
            raise TypeError(msg)
        items.append(contribution)
    ordered = tuple(sorted(items, key=lambda item: item.order_key))
    forbidden = any(item.op is TargetRuleOp.FORBID for item in ordered)
    permitted = any(item.op is TargetRuleOp.PERMIT for item in ordered)
    return TargetQueryResult(False if forbidden else permitted or base_allowed, ordered)


def public_actor(state: Any, player: PlayerId) -> PublicActorState | None:
    """Snapshot only publicly visible actor facts for a pure rule query."""

    member = state.players.get(player)
    if member is None:
        return None
    return PublicActorState(
        player,
        member.health,
        member.max_health,
        member.alive,
        hand_count=len(state.hand(player)),
    )


def build_target_query(
    state: Any,
    *,
    source: PlayerId,
    target: PlayerId,
    name: str,
    operation: CardOperation = CardOperation.USE,
    purpose: TargetPurpose = TargetPurpose.CARD_USE,
    card_use: CardUseId | None = None,
    card_effect: CardEffectId | None = None,
    source_skill: SkillId | None = None,
    generated_by: str | None = None,
) -> TargetQuery:
    """Build a typed public query for one source/target card-use pair."""

    source_state = public_actor(state, source)
    if source_state is None:
        msg = f"target query source {source!r} is not seated"
        raise ValueError(msg)
    target_state = public_actor(state, target)
    if target_state is None:
        msg = f"target query target {target!r} is not seated"
        raise ValueError(msg)
    return TargetQuery(
        source_state,
        target_state,
        name,
        operation,
        purpose=purpose,
        card_use=card_use,
        card_effect=card_effect,
        source_skill=source_skill,
        generated_by=generated_by,
    )


__all__ = [
    "TargetContribution",
    "TargetPurpose",
    "TargetQuery",
    "TargetQueryResult",
    "TargetRuleOp",
    "build_target_query",
    "evaluate_target_rules",
    "public_actor",
]
