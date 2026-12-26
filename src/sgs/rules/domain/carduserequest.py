"""Public typed intent for one complete logical-card use.

Rule authors describe *what* logical card is being used, with which physical
materials, targets and optional selections. The selected rule packet owns the
legality validator, commit-point bookkeeping and resolution implementation.
Physical ownership, active grants and current targets are revalidated by that
implementation when the request is planned and committed; constructing this
value never grants permission to move a card.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from sgs.contracts.ids import CardId, InvocationId, PlayerId, SkillId

from .cardplay import (
    CardOperation,
    CommittedCard,
    ViewAsContext,
    ViewAsOrigin,
    material_supplied_by,
)
from .carduse import CardEffect, CardUse
from .ruleeffects import DisableCapabilities, ResponseRuleModifier, RuleModifier


class UseWaiver(StrEnum):
    """One ordinary card-use restriction a trusted request may waive.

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
    """Explicit typed waivers for ordinary card-use restrictions.

    Only rule-pack implementations that own a particular forced-use mechanic
    construct non-empty waivers. The public bound-player author surface accepts
    a logical card use without an arbitrary waiver dump.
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
class UseRuleEffect:
    """Declare one rule effect whose lifetime is this concrete card use.

    The selected rule packet applies the effect after the use identity is
    allocated and revokes it on normal use settlement. Its correlation is the
    exact allocated ``CardUseId`` rather than a skill instance or broad
    source-tag match, so nested uses from the same grant cannot inherit it.
    """

    modifier: RuleModifier
    subject: PlayerId | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.modifier, (DisableCapabilities, ResponseRuleModifier)):
            msg = "use-bound rule effect needs a supported RuleModifier"
            raise ValueError(msg)
        if self.subject is not None and (
            isinstance(self.subject, bool) or not isinstance(self.subject, int) or self.subject <= 0
        ):
            msg = "use-bound rule-effect subject must be a positive player id or None"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class CardUseInvocation:
    """Validated active skill-invocation provenance supplied by the interpreter."""

    skill: SkillId
    instance: int
    invocation_id: InvocationId


@dataclass(frozen=True, slots=True)
class UseCardRequest:
    """One logical card use/play request, fresh or already committed.

    ``committed`` is ``None`` when the shared entry should validate and commit
    the physical materials. It is set for a card committed earlier by response
    collection; in that case the request's name, materials, operation, and
    attribution must equal the committed logical card. ``selections`` carries
    card-specific extra player choices beyond ``targets`` without changing the
    ``CardUse`` target list.
    """

    user: PlayerId
    name: str
    targets: tuple[PlayerId, ...] = ()
    materials: tuple[CardId, ...] = ()
    operation: CardOperation = CardOperation.USE
    source_skill: SkillId | None = None
    source_instance: int | None = None
    source_equipment: CardId | None = None
    reason: str = "use card"
    commit_reason: str | None = None
    permission: UsePermission = UsePermission()
    committed: CommittedCard | None = None
    selections: tuple[PlayerId, ...] = ()
    rule_effects: tuple[UseRuleEffect, ...] = ()
    generated_by: str | None = None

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
        if self.source_equipment is not None:
            if (
                isinstance(self.source_equipment, bool)
                or not isinstance(self.source_equipment, int)
                or self.source_equipment <= 0
            ):
                msg = "card-use source_equipment must be a positive card id or None"
                raise ValueError(msg)
            if self.source_skill is not None or self.source_instance is not None:
                msg = "card-use cannot combine skill and equipment conversion sources"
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
        if not isinstance(self.rule_effects, tuple) or any(
            not isinstance(item, UseRuleEffect) for item in self.rule_effects
        ):
            msg = "card-use rule_effects must be a tuple of UseRuleEffect values"
            raise ValueError(msg)
        if self.generated_by is not None:
            if not isinstance(self.generated_by, str) or not self.generated_by.strip():
                msg = "card-use generated_by must be a non-empty string or None"
                raise ValueError(msg)
            if self.materials:
                msg = "a material-less generated card use cannot carry physical materials"
                raise ValueError(msg)
            if self.committed is not None:
                msg = "a material-less generated card use cannot reuse a committed card"
                raise ValueError(msg)
            if self.source_skill is not None or self.source_instance is not None:
                msg = "generated card-use provenance uses generated_by, not converted-card fields"
                raise ValueError(msg)
            if self.source_equipment is not None:
                msg = "generated card-use provenance cannot name an equipment source"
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
                self.source_equipment,
            ) != (
                logical.name,
                logical.materials,
                logical.operation,
                logical.source_skill,
                logical.source_instance,
                logical.source_equipment,
            ):
                msg = "card-use request does not match its committed logical card"
                raise ValueError(msg)
            if tuple(move.card for move in self.committed.moves) != logical.materials:
                msg = "card-use commitment moves do not match its logical materials"
                raise ValueError(msg)
            material_owner = self.user if logical.provided_by is None else logical.provided_by
            if any(not material_supplied_by(move, material_owner) for move in self.committed.moves):
                msg = (
                    "card-use user must own every committed material"
                    if logical.provided_by is None
                    else "card-use committed materials must come from their declared provider"
                )
                raise ValueError(msg)

    @property
    def view_as_context(self) -> ViewAsContext:
        """Typed scope for validating a converted fresh request.

        Ordinary play proposals are proactive. A trusted rule that waives the
        user's play-phase requirement marks an explicit forced use; response
        PLAY requests are already consumed in their own response window.
        """

        if self.operation is CardOperation.PLAY:
            origin = ViewAsOrigin.RESPONSE
        elif self.permission.waives(UseWaiver.PLAY_PHASE):
            origin = ViewAsOrigin.FORCED
        else:
            origin = ViewAsOrigin.PROACTIVE
        return ViewAsContext(operation=self.operation, origin=origin)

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
        rule_effects: tuple[UseRuleEffect, ...] = (),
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
            source_equipment=logical.source_equipment,
            reason=reason,
            commit_reason=commit_reason,
            permission=permission,
            committed=committed,
            selections=selections,
            rule_effects=rule_effects,
        )


@dataclass(frozen=True, slots=True)
class CardUseExecution[T]:
    """Shared settlement identities paired with one handler-specific outcome."""

    committed: CommittedCard
    use: CardUse
    effects: tuple[CardEffect, ...]
    outcome: T


@dataclass(frozen=True, slots=True)
class GeneratedCardUseExecution[T]:
    """Shared settlement identities for a material-less generated virtual use."""

    use: CardUse
    effects: tuple[CardEffect, ...]
    outcome: T


__all__ = [
    "CardUseExecution",
    "CardUseInvocation",
    "GeneratedCardUseExecution",
    "UseCardRequest",
    "UsePermission",
    "UseRuleEffect",
    "UseWaiver",
]
