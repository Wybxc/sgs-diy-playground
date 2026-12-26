"""Persistent rule effects and unified capability-validity queries.

A :class:`RuleEffect` models a rule-state change that is applied at one
explicit game timing and remains active until a rule-provided revocation
condition matches a semantic rule event (or until rule code revokes its
handle). It is intentionally independent of host-language scope stacks such
as :class:`~sgs.rules.domain.resolution.Resolution`: Qinggang Sword's armor
disable, for example, can begin after a Slash targets a character and end at
one of several distinct settlement milestones, including a Dodge before the
Slash effect frame closes.

Effects have their own deterministic :class:`RuleEffectId`. Revocation is by
effect identity, never by looking up whether the originating capability is
still active; removing the weapon or skill that produced an effect therefore
does not implicitly remove already-applied effects, and revoking one effect
does not restore a capability while another active effect still disables it.
The per-runtime :class:`RuleEffectLedger` records both applications and
revocations through an optional observer so traces can reconstruct effect
lifetimes.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Any, ClassVar, Literal

from sgs.contracts.ids import (
    CapabilityGrantId,
    CardEffectId,
    CardUseId,
    PlayerId,
    RuleEffectId,
    SkillId,
)

from .responsequery import (
    PublicActorState,
    ResponseContribution,
    ResponseQuery,
    ResponseRuleOp,
)
from .targetquery import TargetContribution, TargetQuery, TargetRuleOp

if TYPE_CHECKING:
    from sgs.engine.authority import RuntimeAuthority
    from sgs.engine.runtime import GameRuntime
    from sgs.engine.state import GameState


class CapabilityCategory(StrEnum):
    """Broad capability family targeted by a rule modifier."""

    ARMOR = "armor"
    WEAPON = "weapon"
    TREASURE = "treasure"
    MOUNT = "mount"
    SKILL = "skill"


@dataclass(frozen=True, slots=True)
class DisableCapabilities:
    """Disable every capability in ``category`` for the effect's subject."""

    category: CapabilityCategory
    kind: ClassVar[str] = "disable_capabilities"

    def __post_init__(self) -> None:
        if not isinstance(self.category, CapabilityCategory):
            msg = f"unknown capability category {self.category!r}"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class ResponseRuleModifier:
    """Contribute one conditional response permission decision.

    ``when`` receives the immutable public :class:`ResponseQuery` and must be a
    pure predicate. The temporary effect's own identity and lifetime are
    tracked by :class:`RuleEffect`, independent of the originating grant.
    """

    op: ResponseRuleOp
    when: Callable[[ResponseQuery], bool] | None = None
    layer: int = 0
    priority: int = 0
    reason: str = ""
    kind: ClassVar[str] = "response_rule"

    def __post_init__(self) -> None:
        if not isinstance(self.op, ResponseRuleOp):
            msg = f"unknown response rule operation {self.op!r}"
            raise ValueError(msg)
        if self.when is not None and not callable(self.when):
            msg = "response rule condition must be callable or None"
            raise ValueError(msg)
        for label, value in (("layer", self.layer), ("priority", self.priority)):
            if isinstance(value, bool) or not isinstance(value, int):
                msg = f"response rule {label} must be an integer"
                raise ValueError(msg)
        if not isinstance(self.reason, str):
            msg = "response rule reason must be a string"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class TargetRuleModifier:
    """Contribute one conditional target-legality decision.

    ``when`` receives the immutable public :class:`TargetQuery` and must be a
    pure predicate. The temporary effect's own identity and lifetime are
    tracked by :class:`RuleEffect`, independent of the originating grant.
    """

    op: TargetRuleOp
    when: Callable[[TargetQuery], bool] | None = None
    layer: int = 0
    priority: int = 0
    reason: str = ""
    kind: ClassVar[str] = "target_rule"

    def __post_init__(self) -> None:
        if not isinstance(self.op, TargetRuleOp):
            msg = f"unknown target rule operation {self.op!r}"
            raise ValueError(msg)
        if self.when is not None and not callable(self.when):
            msg = "target rule condition must be callable or None"
            raise ValueError(msg)
        for label, value in (("layer", self.layer), ("priority", self.priority)):
            if isinstance(value, bool) or not isinstance(value, int):
                msg = f"target rule {label} must be an integer"
                raise ValueError(msg)
        if not isinstance(self.reason, str):
            msg = "target rule reason must be a string"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class DamageQuery:
    """Read-only public context for one damage-amount correction.

    ``card_name`` is the logical card name whose effect is causing the damage
    when known (for example 【杀】/【火杀】/【雷杀】/【决斗】), not the
    physical material name. A modifier evaluates this immutable snapshot and
    never receives the mutable ``DamageEditor``.
    """

    source: PublicActorState | None
    target: PublicActorState
    amount: int
    nature: str
    card_name: str | None = None
    source_skill: SkillId | None = None
    source_effect: CardEffectId | None = None
    source_use: CardUseId | None = None

    def __post_init__(self) -> None:
        if self.source is not None and not isinstance(self.source, PublicActorState):
            msg = "damage query source must be a PublicActorState or None"
            raise TypeError(msg)
        if not isinstance(self.target, PublicActorState):
            msg = "damage query target must be a PublicActorState"
            raise TypeError(msg)
        if isinstance(self.amount, bool) or not isinstance(self.amount, int) or self.amount < 0:
            msg = "damage query amount must be a non-negative integer"
            raise ValueError(msg)
        if not isinstance(self.nature, str) or not self.nature.strip():
            msg = "damage query nature must be a non-empty string"
            raise ValueError(msg)
        if self.card_name is not None and (
            not isinstance(self.card_name, str) or not self.card_name.strip()
        ):
            msg = "damage query card_name must be a non-empty string or None"
            raise ValueError(msg)
        if self.source_skill is not None and (
            not isinstance(self.source_skill, str) or not self.source_skill.strip()
        ):
            msg = "damage query source_skill must be a non-empty SkillId or None"
            raise ValueError(msg)
        for label, value in (
            ("source effect", self.source_effect),
            ("source use", self.source_use),
        ):
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, int) or value <= 0
            ):
                msg = f"damage query {label} must be a positive integer or None"
                raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class DamageRuleModifier:
    """Contribute one conditional final-damage amount correction.

    ``when`` receives the immutable public :class:`DamageQuery` and must be a
    pure predicate. Positive and negative deltas both compose additively in
    deterministic source order, with the final value floored at zero.
    """

    delta: int
    when: Callable[[DamageQuery], bool] | None = None
    layer: int = 0
    priority: int = 0
    reason: str = ""
    kind: ClassVar[str] = "damage_rule"

    def __post_init__(self) -> None:
        if isinstance(self.delta, bool) or not isinstance(self.delta, int):
            msg = "damage rule delta must be an integer"
            raise ValueError(msg)
        if self.when is not None and not callable(self.when):
            msg = "damage rule condition must be callable or None"
            raise ValueError(msg)
        for label, value in (("layer", self.layer), ("priority", self.priority)):
            if isinstance(value, bool) or not isinstance(value, int):
                msg = f"damage rule {label} must be an integer"
                raise ValueError(msg)
        if not isinstance(self.reason, str):
            msg = "damage rule reason must be a string"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class DamageContribution:
    """One source-attributed damage correction applied in deterministic order."""

    source: str
    delta: int
    layer: int = 0
    priority: int = 0
    seat: int = 0
    instance: int = 0
    reason: str = ""

    @property
    def order_key(self) -> tuple[int, int, int, int, str]:
        return (self.layer, self.priority, self.seat, self.instance, self.source)


@dataclass(frozen=True, slots=True)
class NumericRuleModifier:
    """One temporary owner-scoped numeric rule correction.

    The concrete skill modifier type may subclass this domain record while
    retaining its author-facing enum and declaration. Application creates an
    independent :class:`RuleEffect` identity and lifetime instead of mutating
    static content or a skill grant's compiled modifiers.
    """

    key: str
    layer: int
    priority: int
    op: str
    value: int
    reason: str = ""
    kind: ClassVar[str] = "numeric_modifier"

    def __post_init__(self) -> None:
        if not isinstance(self.key, str) or not self.key.strip():
            msg = "numeric rule modifier key must be a non-empty string"
            raise ValueError(msg)
        for label, value in (("layer", self.layer), ("priority", self.priority)):
            if isinstance(value, bool) or not isinstance(value, int):
                msg = f"numeric rule modifier {label} must be an integer"
                raise ValueError(msg)
        if self.op not in {"add", "set", "set_base", "unlimited", "prohibit"}:
            msg = f"unknown numeric rule modifier operation {self.op!r}"
            raise ValueError(msg)
        if isinstance(self.value, bool) or not isinstance(self.value, int):
            msg = "numeric rule modifier value must be an integer"
            raise ValueError(msg)
        if not isinstance(self.reason, str):
            msg = "numeric rule modifier reason must be a string"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class ExpireSkillGrant:
    """Expire one concrete temporary skill grant when this effect is revoked."""

    instance: int
    skill: SkillId
    kind: ClassVar[str] = "expire_skill_grant"

    def __post_init__(self) -> None:
        if (
            isinstance(self.instance, bool)
            or not isinstance(self.instance, int)
            or self.instance <= 0
        ):
            msg = f"expiring skill grant instance must be positive, got {self.instance!r}"
            raise ValueError(msg)
        if not isinstance(self.skill, str) or not self.skill.strip():
            msg = "expiring skill grant needs a non-empty SkillId"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class AfterDamageRecovery:
    """Recover health after a matching actual damage event on the subject.

    ``amount=None`` recovers up to the damage fact's final amount; an integer
    recovers that fixed positive amount. A one-shot effect is revoked when the
    matching damage settles, even if the subject is already at full health or
    dead and no health can be restored. All matching one-shots are consumed
    before the first recovery can start a nested damage resolution.
    The caller's effect lifetime is
    otherwise controlled by its ``RuleEffectUntil`` milestones.
    """

    amount: int | None = None
    when: Callable[[Any], bool] | None = None
    one_shot: bool = True
    reason: str = ""
    kind: ClassVar[str] = "after_damage_recovery"

    def __post_init__(self) -> None:
        if self.amount is not None and (
            isinstance(self.amount, bool) or not isinstance(self.amount, int) or self.amount <= 0
        ):
            msg = "after-damage recovery amount must be a positive integer or None"
            raise ValueError(msg)
        if self.when is not None and not callable(self.when):
            msg = "after-damage recovery condition must be callable or None"
            raise ValueError(msg)
        if not isinstance(self.one_shot, bool):
            msg = "after-damage recovery one_shot must be a bool"
            raise ValueError(msg)
        if not isinstance(self.reason, str):
            msg = "after-damage recovery reason must be a string"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class NumericModifierContribution:
    """One source-attributed numeric contribution from an active rule effect."""

    source: str
    op: str
    value: int
    layer: int
    priority: int
    seat: int
    instance: int = 0
    reason: str = ""

    @property
    def order_key(self) -> tuple[int, int, int, int, str]:
        return (self.layer, self.priority, self.seat, self.instance, self.source)


type RuleModifier = (
    DisableCapabilities
    | ResponseRuleModifier
    | TargetRuleModifier
    | DamageRuleModifier
    | AfterDamageRecovery
    | ExpireSkillGrant
    | NumericRuleModifier
)


def _validate_optional_id(label: str, value: object) -> None:
    if value is None:
        return
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        msg = f"{label} must be a positive integer or None"
        raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class RuleEffectUntil:
    """Declarative revocation condition matched against semantic rule events.

    Every supplied field must match; omitted fields are wildcards. The timing
    is a game-semantic milestone, not a call-stack scope name.
    """

    timing: str
    subject: PlayerId | None = None
    card_use: CardUseId | None = None
    card_effect: CardEffectId | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.timing, str) or not self.timing.strip():
            msg = "rule-effect termination timing must be a non-empty string"
            raise ValueError(msg)
        _validate_optional_id("rule-effect termination subject", self.subject)
        _validate_optional_id("rule-effect termination card use", self.card_use)
        _validate_optional_id("rule-effect termination card effect", self.card_effect)

    def matches(self, event: RuleEffectEvent) -> bool:
        if event.timing != self.timing:
            return False
        if self.subject is not None and event.subject != self.subject:
            return False
        if self.card_use is not None and event.card_use != self.card_use:
            return False
        return not (self.card_effect is not None and event.card_effect != self.card_effect)


@dataclass(frozen=True, slots=True)
class RuleEffectEvent:
    """One semantic rule milestone offered to active effect terminations."""

    timing: str
    subject: PlayerId | None = None
    card_use: CardUseId | None = None
    card_effect: CardEffectId | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.timing, str) or not self.timing.strip():
            msg = "rule-effect event timing must be a non-empty string"
            raise ValueError(msg)
        _validate_optional_id("rule-effect event subject", self.subject)
        _validate_optional_id("rule-effect event card use", self.card_use)
        _validate_optional_id("rule-effect event card effect", self.card_effect)


@dataclass(frozen=True, slots=True)
class RuleEffect:
    """One applied persistent rule-state change with independent identity."""

    id: RuleEffectId
    source: CapabilityGrantId
    subject: PlayerId
    modifier: RuleModifier
    correlation_use: CardUseId | None = None
    correlation_effect: CardEffectId | None = None
    until: tuple[RuleEffectUntil, ...] = ()
    source_owner: PlayerId | None = None

    def applies_to(
        self, card_use: CardUseId | None, card_effect: CardEffectId | None = None
    ) -> bool:
        """Lifetime and scope are independent, even when uses are nested."""

        return (self.correlation_use is None or self.correlation_use == card_use) and (
            self.correlation_effect is None or self.correlation_effect == card_effect
        )


RuleEffectAction = Literal["applied", "revoked"]
RuleEffectObserver = Callable[[RuleEffect, RuleEffectAction], None]


class RuleEffectLedger:
    """Per-runtime active persistent effects and deterministic history."""

    def __init__(
        self,
        observer: RuleEffectObserver | None = None,
        *,
        authority: RuntimeAuthority | None = None,
    ) -> None:
        self._next = 0
        self._active: dict[RuleEffectId, RuleEffect] = {}
        self._records: dict[RuleEffectId, RuleEffect] = {}
        self._observer = observer
        self._authority = authority

    def apply(
        self,
        *,
        source: CapabilityGrantId,
        source_owner: PlayerId | None = None,
        subject: PlayerId,
        modifier: RuleModifier,
        correlation_use: CardUseId | None = None,
        correlation_effect: CardEffectId | None = None,
        until: RuleEffectUntil | tuple[RuleEffectUntil, ...] | None = None,
    ) -> RuleEffect:
        if self._authority is not None:
            self._authority.require_mutation("rule effect apply")
        if not isinstance(source, str) or not source.strip():
            msg = "a rule effect needs a non-empty source capability grant id"
            raise ValueError(msg)
        if isinstance(subject, bool) or not isinstance(subject, int) or subject <= 0:
            msg = f"invalid rule-effect subject {subject!r}"
            raise ValueError(msg)
        if not isinstance(
            modifier,
            (
                DisableCapabilities,
                ResponseRuleModifier,
                TargetRuleModifier,
                DamageRuleModifier,
                AfterDamageRecovery,
                ExpireSkillGrant,
                NumericRuleModifier,
            ),
        ):
            msg = f"unsupported rule modifier {modifier!r}"
            raise ValueError(msg)
        _validate_optional_id("rule-effect source owner", source_owner)
        _validate_optional_id("rule-effect correlation use", correlation_use)
        _validate_optional_id("rule-effect correlation effect", correlation_effect)
        if correlation_use is not None and correlation_effect is not None:
            msg = "a rule effect may correlate to a card use or card effect, not both"
            raise ValueError(msg)
        if until is None:
            conditions: tuple[RuleEffectUntil, ...] = ()
        elif isinstance(until, RuleEffectUntil):
            conditions = (until,)
        elif isinstance(until, tuple) and all(
            isinstance(condition, RuleEffectUntil) for condition in until
        ):
            conditions = until
        else:
            msg = "rule-effect termination conditions must be RuleEffectUntil values"
            raise ValueError(msg)
        self._next += 1
        effect = RuleEffect(
            RuleEffectId(self._next),
            CapabilityGrantId(source),
            subject,
            modifier,
            correlation_use,
            correlation_effect,
            conditions,
            source_owner,
        )
        self._records[effect.id] = effect
        self._active[effect.id] = effect
        if self._observer is not None:
            self._observer(effect, "applied")
        return effect

    def revoke(self, effect: RuleEffect) -> None:
        if self._authority is not None:
            self._authority.require_mutation("rule effect revoke")
        if not isinstance(effect, RuleEffect):
            msg = "revoke needs a RuleEffect"
            raise ValueError(msg)
        if self._active.get(effect.id) != effect:
            msg = f"rule effect {effect.id!r} is not active"
            raise ValueError(msg)
        del self._active[effect.id]
        if self._observer is not None:
            self._observer(effect, "revoked")

    def signal(self, event: RuleEffectEvent) -> tuple[RuleEffect, ...]:
        """Revoke every active effect with a matching rule-provided condition."""

        if self._authority is not None:
            self._authority.require_mutation("rule effect signal")
        if not isinstance(event, RuleEffectEvent):
            msg = "signal needs a RuleEffectEvent"
            raise ValueError(msg)
        revoked: list[RuleEffect] = []
        for effect in tuple(self._active.values()):
            if any(condition.matches(event) for condition in effect.until):
                self.revoke(effect)
                revoked.append(effect)
        return tuple(revoked)

    @property
    def active(self) -> tuple[RuleEffect, ...]:
        return tuple(self._active.values())

    def is_active(self, effect: RuleEffect) -> bool:
        return self._active.get(effect.id) == effect

    def get(self, effect_id: RuleEffectId) -> RuleEffect:
        try:
            return self._records[effect_id]
        except KeyError:
            msg = f"unknown rule effect {effect_id!r}"
            raise ValueError(msg) from None

    def disables_capabilities(self, subject: PlayerId, category: CapabilityCategory) -> bool:
        """Unified validity query: whether any active effect disables the category."""

        if not isinstance(category, CapabilityCategory):
            msg = f"unknown capability category {category!r}"
            raise ValueError(msg)
        return any(
            effect.subject == subject
            and isinstance(effect.modifier, DisableCapabilities)
            and effect.modifier.category is category
            for effect in self._active.values()
        )

    def numeric_modifiers(
        self,
        key: str,
        *,
        subject: PlayerId,
        card_use: CardUseId | None = None,
        card_effect: CardEffectId | None = None,
    ) -> tuple[NumericRuleModifier, ...]:
        """Return active temporary numeric corrections for ``subject`` and ``key``."""

        return tuple(
            effect.modifier
            for effect in self._active.values()
            if effect.subject == subject
            and isinstance(effect.modifier, NumericRuleModifier)
            and effect.modifier.key == key
            and effect.applies_to(card_use, card_effect)
        )

    def numeric_modifier_contributions(
        self,
        key: str,
        *,
        state: GameState,
        subject: PlayerId,
        card_use: CardUseId | None = None,
        card_effect: CardEffectId | None = None,
    ) -> tuple[NumericModifierContribution, ...]:
        """Return active temporary numeric corrections with stable source identities."""

        nominal_seat = state.players[subject].seat if subject in state.players else 0
        contributions: list[NumericModifierContribution] = []
        for effect in self._active.values():
            modifier = effect.modifier
            if (
                effect.subject != subject
                or not isinstance(modifier, NumericRuleModifier)
                or modifier.key != key
                or not effect.applies_to(card_use, card_effect)
            ):
                continue
            contributions.append(
                NumericModifierContribution(
                    source=f"rule_effect:{int(effect.id)}:{effect.source}",
                    op=modifier.op,
                    value=modifier.value,
                    layer=modifier.layer,
                    priority=modifier.priority,
                    seat=nominal_seat,
                    instance=0,
                    reason=modifier.reason or str(effect.source),
                )
            )
        return tuple(contributions)

    def response_contributions(
        self, state: GameState, query: ResponseQuery
    ) -> tuple[ResponseContribution, ...]:
        """Evaluate active response-rule effects without mutating any state."""

        contributions: list[ResponseContribution] = []
        for effect in self._active.values():
            modifier = effect.modifier
            if not isinstance(modifier, ResponseRuleModifier):
                continue
            if not effect.applies_to(query.card_use, query.card_effect):
                continue
            if modifier.when is not None and not bool(modifier.when(query)):
                continue
            member = state.players.get(effect.subject)
            seat = 0 if member is None else member.seat
            contributions.append(
                ResponseContribution(
                    source=f"rule_effect:{int(effect.id)}:{effect.source}",
                    op=modifier.op,
                    layer=modifier.layer,
                    priority=modifier.priority,
                    seat=seat,
                    instance=0,
                    reason=modifier.reason or str(effect.source),
                )
            )
        return tuple(contributions)

    def target_contributions(
        self, state: GameState, query: TargetQuery
    ) -> tuple[TargetContribution, ...]:
        """Evaluate active target-rule effects without mutating any state."""

        contributions: list[TargetContribution] = []
        for effect in self._active.values():
            modifier = effect.modifier
            if not isinstance(modifier, TargetRuleModifier):
                continue
            if not effect.applies_to(query.card_use, query.card_effect):
                continue
            if modifier.when is not None and not bool(modifier.when(query)):
                continue
            member = state.players.get(effect.subject)
            seat = 0 if member is None else member.seat
            contributions.append(
                TargetContribution(
                    source=f"rule_effect:{int(effect.id)}:{effect.source}",
                    op=modifier.op,
                    layer=modifier.layer,
                    priority=modifier.priority,
                    seat=seat,
                    instance=0,
                    reason=modifier.reason or str(effect.source),
                )
            )
        return tuple(contributions)

    def damage_contributions(
        self, state: GameState, query: DamageQuery
    ) -> tuple[DamageContribution, ...]:
        """Evaluate active damage-amount corrections in deterministic source order."""

        contributions: list[DamageContribution] = []
        for effect in self._active.values():
            modifier = effect.modifier
            if not isinstance(modifier, DamageRuleModifier):
                continue
            if not effect.applies_to(query.source_use, query.source_effect):
                continue
            if modifier.when is not None and not bool(modifier.when(query)):
                continue
            member = state.players.get(effect.subject)
            seat = 0 if member is None else member.seat
            contributions.append(
                DamageContribution(
                    source=f"rule_effect:{int(effect.id)}:{effect.source}",
                    delta=modifier.delta,
                    layer=modifier.layer,
                    priority=modifier.priority,
                    seat=seat,
                    instance=0,
                    reason=modifier.reason or str(effect.source),
                )
            )
        contributions.sort(key=lambda contribution: contribution.order_key)
        return tuple(contributions)

    def after_damage_recoveries(self, *, subject: PlayerId, damage: Any) -> tuple[RuleEffect, ...]:
        """Return matching one-shot/general recovery effects in effect-id order."""

        matches = [
            effect
            for effect in self._active.values()
            if effect.subject == subject
            and isinstance(effect.modifier, AfterDamageRecovery)
            and effect.correlation_use is None
            and (
                effect.correlation_effect is None
                or effect.correlation_effect == damage.source_effect
            )
            and (effect.modifier.when is None or bool(effect.modifier.when(damage)))
        ]
        matches.sort(key=lambda effect: int(effect.id))
        return tuple(matches)


def rule_effect_ledger(runtime: GameRuntime) -> RuleEffectLedger:
    """Return the persistent rule-effect ledger owned by the game session."""

    from .session import get_session

    return get_session(runtime).rule_effects


__all__ = [
    "AfterDamageRecovery",
    "CapabilityCategory",
    "DamageContribution",
    "DamageQuery",
    "DamageRuleModifier",
    "DisableCapabilities",
    "ExpireSkillGrant",
    "NumericModifierContribution",
    "NumericRuleModifier",
    "ResponseRuleModifier",
    "RuleEffect",
    "RuleEffectAction",
    "RuleEffectEvent",
    "RuleEffectLedger",
    "RuleEffectObserver",
    "RuleEffectUntil",
    "RuleModifier",
    "TargetRuleModifier",
    "rule_effect_ledger",
]
