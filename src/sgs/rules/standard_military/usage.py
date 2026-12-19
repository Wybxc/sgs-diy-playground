"""Unified logical-card use requests, permissions, and execution entry.

A :class:`UseCardRequest` describes one card use or play independently of the
caller's convenience method: normal play, a forced use initiated by another
card (such as 借刀杀人 requiring a Slash), or a future converted/virtual use.
:class:`UsePermission` lists ordinary use restrictions waived by the invoking
rule, rather than turning off all legality or effect semantics; card-specific
handlers remain responsible for the card's own requirements and resolution.

:func:`use_card` is the shared execution entry. It dispatches the request to a
registered card-use rule, lets that rule plan legality and commit-time
bookkeeping, then opens either a fresh ``settle_card_use`` commitment or an
``open_committed_use`` wrapper for an already committed response card. The
handler resolves inside the resulting :class:`CardUseSettlement` so all callers
share one use identity, resolution-frame, and effect lifecycle.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Protocol

from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.rules.domain import (
    CardEffect,
    CardOperation,
    CardUse,
    CommittedCard,
    RuleViolation,
    open_committed_use,
    settle_card_use,
)

if TYPE_CHECKING:
    from sgs.rules.domain import CardUseSettlement

    from .play import ClosedPlayRules


class UseWaiver(StrEnum):
    """One ordinary card-use restriction a request permission may waive.

    ``PLAY_PHASE`` skips the user's own entered play-phase requirement.
    ``TARGET_RANGE`` skips the target distance/attack-range check. ``USE_LIMIT``
    skips the card's use-limit check and does not charge its commit-time use
    count. ``WINE`` ignores an armed Wine bonus and leaves it armed for a later
    Slash. Card-specific requirements and effect resolution are never waived.
    """

    PLAY_PHASE = "play_phase"
    USE_LIMIT = "use_limit"
    WINE = "wine"
    TARGET_RANGE = "target_range"


@dataclass(frozen=True, slots=True)
class UsePermission:
    """Explicit request-scoped waivers for ordinary card-use restrictions.

    A waived restriction is not checked and is not recorded as consumed by
    this use; non-waived restrictions retain their normal checks and commit
    bookkeeping.
    """

    waivers: frozenset[UseWaiver] = frozenset()

    def __post_init__(self) -> None:
        if not isinstance(self.waivers, frozenset) or any(
            not isinstance(waiver, UseWaiver) for waiver in self.waivers
        ):
            msg = "use permission waivers must be a frozenset of UseWaiver values"
            raise ValueError(msg)

    def waives(self, waiver: UseWaiver) -> bool:
        if not isinstance(waiver, UseWaiver):
            msg = f"unknown use waiver {waiver!r}"
            raise ValueError(msg)
        return waiver in self.waivers


@dataclass(frozen=True, slots=True)
class UseCardRequest:
    """One card use/play request, fresh or already committed.

    ``committed`` is ``None`` when ``use_card`` should validate and commit the
    physical materials. It is set for a card committed earlier by response
    collection (for example the Slash chosen for 借刀杀人); in that case the
    request's name, materials, operation, and attribution must equal the
    committed logical card. ``selections`` carries card-specific extra player
    choices beyond ``targets`` (for example the victim selected by 借刀杀人);
    they distinguish actions and feed rule planning without changing the
    ``CardUse`` target list.
    """

    user: PlayerId
    name: str
    targets: tuple[PlayerId, ...] = ()
    materials: tuple[CardId, ...] = ()
    operation: CardOperation = CardOperation.USE
    source_skill: SkillId | None = None
    source_instance: int | None = None
    reason: str = "use card"
    commit_reason: str | None = None
    permission: UsePermission = UsePermission()
    committed: CommittedCard | None = None
    selections: tuple[PlayerId, ...] = ()

    def __post_init__(self) -> None:
        if isinstance(self.user, bool) or not isinstance(self.user, int) or self.user <= 0:
            msg = f"invalid card-use user {self.user!r}"
            raise ValueError(msg)
        if not isinstance(self.name, str) or not self.name.strip():
            msg = "a card-use request needs a non-empty card name"
            raise ValueError(msg)
        for field_name, values in (
            ("targets", self.targets),
            ("materials", self.materials),
            ("selections", self.selections),
        ):
            if not isinstance(values, tuple) or any(
                isinstance(value, bool) or not isinstance(value, int) or value <= 0
                for value in values
            ):
                msg = f"card-use {field_name} must be a tuple of positive integers"
                raise ValueError(msg)
        if not isinstance(self.operation, CardOperation):
            msg = f"unknown card-use operation {self.operation!r}"
            raise ValueError(msg)
        if self.source_skill is not None and (
            not isinstance(self.source_skill, str) or not self.source_skill.strip()
        ):
            msg = "card-use source_skill must be a non-empty string or None"
            raise ValueError(msg)
        if self.source_instance is not None and (
            isinstance(self.source_instance, bool)
            or not isinstance(self.source_instance, int)
            or self.source_instance < 0
        ):
            msg = "card-use source_instance must be a non-negative integer or None"
            raise ValueError(msg)
        if not isinstance(self.reason, str) or not self.reason.strip():
            msg = "a card-use request needs a non-empty reason"
            raise ValueError(msg)
        if self.commit_reason is not None and (
            not isinstance(self.commit_reason, str) or not self.commit_reason.strip()
        ):
            msg = "card-use commit_reason must be a non-empty string or None"
            raise ValueError(msg)
        if not isinstance(self.permission, UsePermission):
            msg = "card-use permission must be a UsePermission"
            raise ValueError(msg)
        if self.committed is not None:
            if not isinstance(self.committed, CommittedCard):
                msg = "card-use committed must be a CommittedCard or None"
                raise ValueError(msg)
            logical = self.committed.logical
            if (
                self.name,
                self.materials,
                self.operation,
                self.source_skill,
                self.source_instance,
            ) != (
                logical.name,
                logical.materials,
                logical.operation,
                logical.source_skill,
                logical.source_instance,
            ):
                msg = "card-use request does not match its committed logical card"
                raise ValueError(msg)
            if tuple(move.card for move in self.committed.moves) != logical.materials:
                msg = "card-use commitment moves do not match its logical materials"
                raise ValueError(msg)
            if any(move.from_zone.owner != self.user for move in self.committed.moves):
                msg = "card-use user must own every committed material"
                raise ValueError(msg)

    @classmethod
    def for_committed(
        cls,
        committed: CommittedCard,
        *,
        user: PlayerId,
        targets: tuple[PlayerId, ...] = (),
        selections: tuple[PlayerId, ...] = (),
        reason: str = "use card",
        commit_reason: str | None = None,
        permission: UsePermission = UsePermission(),
    ) -> UseCardRequest:
        """Build a request whose logical card was already committed."""

        logical = committed.logical
        return cls(
            user=user,
            name=logical.name,
            targets=targets,
            materials=logical.materials,
            operation=logical.operation,
            source_skill=logical.source_skill,
            source_instance=logical.source_instance,
            reason=reason,
            commit_reason=commit_reason,
            permission=permission,
            committed=committed,
            selections=selections,
        )


@dataclass(frozen=True, slots=True)
class RecastRequest:
    """One logical card recast request (not a card use or play).

    Recast moves one physical hand card to discard and performs the card's
    recast action without opening ``CardUse``/``CardEffect`` identities.
    """

    user: PlayerId
    name: str
    card: CardId
    reason: str

    def __post_init__(self) -> None:
        if isinstance(self.user, bool) or not isinstance(self.user, int) or self.user <= 0:
            msg = f"invalid recast user {self.user!r}"
            raise ValueError(msg)
        if not isinstance(self.name, str) or not self.name.strip():
            msg = "a recast request needs a non-empty card name"
            raise ValueError(msg)
        if isinstance(self.card, bool) or not isinstance(self.card, int) or self.card <= 0:
            msg = f"invalid recast card {self.card!r}"
            raise ValueError(msg)
        if not isinstance(self.reason, str) or not self.reason.strip():
            msg = "a recast request needs a non-empty reason"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class CardRecastExecution[T]:
    """A completed recast card paired with its rule-specific outcome."""

    card: CardId
    outcome: T


@dataclass(frozen=True, slots=True)
class CardUseExecution[T]:
    """Shared settlement identities paired with one handler-specific outcome."""

    committed: CommittedCard
    use: CardUse
    effects: tuple[CardEffect, ...]
    outcome: T


class CardUsePlan(Protocol):
    """Rule-specific plan produced before commitment and resolved inside it."""

    @property
    def on_commit(self) -> Callable[[], None] | None: ...

    async def resolve(self, settlement: CardUseSettlement) -> Any: ...


class CardUseRule(Protocol):
    """Card-specific legality, proposal and resolution rule selected by name."""

    def accepts(self, name: str) -> bool: ...

    def propose(self, rules: ClosedPlayRules, player: PlayerId) -> tuple[UseCardRequest, ...]: ...

    def plan(self, rules: ClosedPlayRules, request: UseCardRequest) -> CardUsePlan: ...


class CardRecastPlan(Protocol):
    """Rule-specific plan resolved through the recast action entry."""

    async def resolve(self) -> Any: ...


class CardRecastRule(Protocol):
    """Card-specific recast proposal, legality and resolution rule."""

    def accepts_recast(self, name: str) -> bool: ...

    def propose_recasts(
        self, rules: ClosedPlayRules, player: PlayerId
    ) -> tuple[RecastRequest, ...]: ...

    def plan_recast(self, rules: ClosedPlayRules, request: RecastRequest) -> CardRecastPlan: ...


def registered_recast_rules() -> tuple[CardRecastRule, ...]:
    """Return the production card-recast rules currently registered."""

    from .tricks import IRON_CHAIN_RECAST_RULE

    return (IRON_CHAIN_RECAST_RULE,)


def _recast_rule_for(name: str, rules: ClosedPlayRules) -> CardRecastRule:
    for rule in registered_recast_rules():
        if rule.accepts_recast(name):
            return rule
    msg = f"no production recast rule is registered for {name!r}"
    raise rules.violation(msg)


def plan_recast(rules: ClosedPlayRules, request: RecastRequest) -> CardRecastPlan:
    """Validate a recast request and return its side-effect-free plan."""

    if not isinstance(request, RecastRequest):
        msg = "plan_recast needs a RecastRequest"
        raise ValueError(msg)
    return _recast_rule_for(request.name, rules).plan_recast(rules, request)


async def recast_card(rules: ClosedPlayRules, request: RecastRequest) -> CardRecastExecution[Any]:
    """Execute one logical card recast through the shared production entry."""

    plan = plan_recast(rules, request)
    outcome = await plan.resolve()
    return CardRecastExecution(request.card, outcome)


def registered_card_use_rules() -> tuple[CardUseRule, ...]:
    """Return the production card-use rules currently registered in this slice."""

    from .basic import PEACH_CARD_RULE, SLASH_CARD_RULE, WINE_CARD_RULE
    from .delayed import DELAYED_TRICK_CARD_RULE
    from .equipment import EQUIP_CARD_RULE
    from .tricks import (
        AREA_RESPONSE_CARD_RULE,
        AREA_TARGET_CARD_RULE,
        BORROW_SWORD_CARD_RULE,
        DUEL_CARD_RULE,
        FIRE_ATTACK_CARD_RULE,
        HARVEST_CARD_RULE,
        INSIGHT_CARD_RULE,
        IRON_CHAIN_CARD_RULE,
        PEACH_GARDEN_CARD_RULE,
    )

    return (
        SLASH_CARD_RULE,
        WINE_CARD_RULE,
        PEACH_CARD_RULE,
        EQUIP_CARD_RULE,
        INSIGHT_CARD_RULE,
        DUEL_CARD_RULE,
        PEACH_GARDEN_CARD_RULE,
        AREA_RESPONSE_CARD_RULE,
        AREA_TARGET_CARD_RULE,
        FIRE_ATTACK_CARD_RULE,
        HARVEST_CARD_RULE,
        IRON_CHAIN_CARD_RULE,
        BORROW_SWORD_CARD_RULE,
        DELAYED_TRICK_CARD_RULE,
    )


def _rule_for(name: str, rules: ClosedPlayRules) -> CardUseRule:
    for rule in registered_card_use_rules():
        if rule.accepts(name):
            return rule
    msg = f"no production card-use rule is registered for {name!r}"
    raise rules.violation(msg)


def plan_card_use(rules: ClosedPlayRules, request: UseCardRequest) -> CardUsePlan:
    """Validate a request and return its side-effect-free card-use plan."""

    if not isinstance(request, UseCardRequest):
        msg = "plan_card_use needs a UseCardRequest"
        raise ValueError(msg)
    return _rule_for(request.name, rules).plan(rules, request)


async def use_card(rules: ClosedPlayRules, request: UseCardRequest) -> CardUseExecution[Any]:
    """Execute one logical card use through the shared production entry.

    The selected card rule validates the request and computes commit-point
    bookkeeping before any state changes. A fresh request is then committed
    through ``settle_card_use``; a precommitted request opens its existing
    identity through ``open_committed_use``. Both paths run the same
    ``resolve`` implementation inside the resulting settlement.
    """

    if request.committed is not None:
        try:
            rules.context._card_uses_ledger().require_commit_authorization(
                request.committed,
                user=request.user,
                runtime_token=rules.context._engine._effect_origin,
            )
        except RuleViolation as error:
            raise rules.violation(str(error)) from None
    plan = plan_card_use(rules, request)
    if request.committed is None:
        async with settle_card_use(
            rules.context,
            player=request.user,
            name=request.name,
            materials=request.materials,
            targets=request.targets,
            operation=request.operation,
            source_skill=request.source_skill,
            source_instance=request.source_instance,
            reason=request.reason,
            commit_reason=request.commit_reason,
            on_commit=plan.on_commit,
        ) as settlement:
            outcome = await plan.resolve(settlement)
        return CardUseExecution(
            settlement.committed,
            settlement.use,
            tuple(settlement.effects),
            outcome,
        )
    with open_committed_use(
        rules.context,
        request.committed,
        request.user,
        targets=request.targets,
    ) as settlement:
        outcome = await plan.resolve(settlement)
    return CardUseExecution(
        request.committed,
        settlement.use,
        tuple(settlement.effects),
        outcome,
    )


__all__ = [
    "CardUseExecution",
    "CardUsePlan",
    "CardUseRule",
    "UseCardRequest",
    "UsePermission",
    "UseWaiver",
    "plan_card_use",
    "registered_card_use_rules",
    "use_card",
]
