"""Class-based bound-self authoring API for one general and all its skills.

A general is one ``General`` subclass. Metadata are class attributes and each
capability is a decorated method on that same class::

    class XiahouDun(General):
        id = "standard.xia_hou_dun"
        name = "夏侯惇"
        faction = "魏"
        max_health = 4

        @trigger(GANGLIE, "刚烈", DamageTiming.AFTER)
        async def ganglie(self: BoundPlayer, event: Damage) -> None:
            source = self.player(event.source)
            ...

    @view_as(...) providers are synchronous ``(self: BoundPlayer, use)`` methods
    over a read-only grant binding. ``@active`` combines availability, optional
    pre-commit parameters, limit and handler in one declaration::

        @active(SKILL, "技能", offer="...", when=lambda self: self.is_play_phase())
        async def use(self: BoundPlayer) -> None: ...

    @modifier(...) is a zero-argument synchronous declaration returning static
    ModifierSpec value(s), frozen at compile time.

The class is declarative content, not a live game object. The runtime passes a
BoundPlayer whose permission comes from the current invocation (or read-only
grant for view/availability). General handlers no longer accept SkillContext,
RuleContext, ViewContext, PlayerId or instance parameters.
"""

from __future__ import annotations

import inspect
import re
from collections.abc import Callable, Coroutine, Iterable
from dataclasses import dataclass, field, replace
from typing import Any, ClassVar, Literal, cast

from sgs.contracts.action import SelfResourceStep
from sgs.contracts.choice import Choice, Optional, Options, Subset
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.engine.events import TriggerHandler
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain.cardoptions import select_card_option
from sgs.rules.domain.cardplay import CardOperation, ViewAsContext
from sgs.rules.domain.cardrequest import CardRequest
from sgs.rules.domain.cards import describe
from sgs.rules.domain.context_profiles import wrap_runtime_context
from sgs.rules.domain.damage import typed_window
from sgs.rules.domain.errors import RuleViolation
from sgs.rules.domain.patterns import EventPattern
from sgs.rules.domain.player import BoundPlayer, PlayerRef
from sgs.rules.domain.recoveryquery import RecoveryQuery
from sgs.rules.domain.responsequery import ResponseQuery, ResponseRuleOp
from sgs.rules.domain.selection import SelectionSpec, resolve_selection, selection_available
from sgs.rules.domain.skill import ReadOnlySkillContext, SkillContext
from sgs.rules.domain.targetquery import TargetQuery, TargetRuleOp

from .content import ContentError
from .types import (
    ONCE_PER_GAME_COUNTER,
    ONCE_PER_PHASE_COUNTER,
    ONCE_PER_TURN_COUNTER,
    ActiveRequest,
    ActiveSpec,
    CardZone,
    GeneralDef,
    ModifierSpec,
    OncePerGame,
    OncePerPhase,
    OncePerTurn,
    RecoveryRuleProvider,
    RecoveryRuleSpec,
    ResponseAssistProvider,
    ResponseAssistSpec,
    ResponseRuleProvider,
    ResponseRuleSpec,
    SelectedCards,
    SelectOwnCards,
    SkillCapability,
    SkillDef,
    SkillTag,
    TargetRuleProvider,
    TargetRuleSpec,
    TriggerActivation,
    TriggerSpec,
    ViewAsCapability,
    ViewAsProvider,
    VirtualCard,
)

_CAPABILITY_ATTRIBUTE = "__sgs_general_capability__"
_SKILL_BOUND_ATTRIBUTE = "__sgs_skill_member__"


@dataclass(frozen=True, slots=True)
class _Capability:
    part: str
    skill_id: SkillId | None
    display_name: str
    timing: str = ""
    priority: int = 0
    pattern: EventPattern[Any] | None = None
    offer: str = ""
    steps: tuple[SelfResourceStep, ...] = ()
    when: Callable[[BoundPlayer], bool] | None = None
    parameters: SelectOwnCards | SelectionSpec[Any] | None = None
    limit: OncePerTurn | OncePerPhase | OncePerGame | None = None
    activation: TriggerActivation = TriggerActivation.OPTIONAL
    preview_modifier: ModifierSpec | None = None
    layer: int = 0
    response_op: ResponseRuleOp | None = None
    response_names: frozenset[str] = frozenset()
    response_operations: frozenset[CardOperation] = frozenset()
    response_provider_operation: CardOperation | None = None
    target_op: TargetRuleOp | None = None
    recovery_bonus: int = 0
    reason: str = ""
    material_count: int | None = None


@dataclass(slots=True)
class _SkillBuilder:
    display_name: str
    parts: list[tuple[_Capability, Callable[..., Any]]] = field(default_factory=list)
    description: str = ""
    tags: frozenset[SkillTag] = frozenset()
    declared_by_skill_object: bool = False


@dataclass(frozen=True)
class CompiledGeneral:
    """Static content snapshot compiled from one general class."""

    definition: GeneralDef
    skills: tuple[SkillDef, ...]


def _text(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        msg = f"general declaration needs a non-empty {label}"
        raise ContentError(msg)
    return value


def _skill_identity(skill_id: str | SkillId, display_name: str) -> tuple[SkillId, str]:
    stable_id = SkillId(_text(skill_id, "skill id"))
    return stable_id, _text(display_name, "skill display name")


def _tag[F: Callable[..., Any]](method: F, capability: _Capability) -> F:
    if not inspect.isfunction(method):
        msg = f"{capability.display_name}: capability decorators require a plain method"
        raise ContentError(msg)
    if hasattr(method, _CAPABILITY_ATTRIBUTE) or hasattr(method, _SKILL_BOUND_ATTRIBUTE):
        msg = f"{method.__name__}: a method can declare only one skill capability"
        raise ContentError(msg)
    setattr(method, _CAPABILITY_ATTRIBUTE, capability)
    return method


def _trigger_capability(
    stable_id: SkillId | None,
    name: str,
    timing: str | EventPattern[Any],
    *,
    priority: int,
    limit: OncePerTurn | OncePerPhase | OncePerGame | None,
    activation: TriggerActivation,
    preview_modifier: ModifierSpec | None,
) -> _Capability:
    if isinstance(timing, EventPattern):
        event_timing = timing.timing
        pattern: EventPattern[Any] | None = timing
    else:
        event_timing = _text(timing, "trigger timing")
        pattern = None
    if isinstance(priority, bool) or not isinstance(priority, int):
        msg = f"trigger {name}: priority must be an integer"
        raise ContentError(msg)
    if limit is not None and not isinstance(limit, (OncePerTurn, OncePerPhase, OncePerGame)):
        msg = f"trigger {name}: limit must be OncePerTurn, OncePerPhase, or OncePerGame"
        raise ContentError(msg)
    if not isinstance(activation, TriggerActivation):
        msg = f"trigger {name}: activation must be a TriggerActivation declaration"
        raise ContentError(msg)
    if preview_modifier is not None and (
        not isinstance(preview_modifier, ModifierSpec)
        or activation is not TriggerActivation.MANDATORY
        or limit is not None
    ):
        msg = (
            f"trigger {name}: preview_modifier requires an unlimited mandatory trigger "
            "and a ModifierSpec"
        )
        raise ContentError(msg)
    return _Capability(
        "trigger",
        stable_id,
        name,
        timing=event_timing,
        priority=priority,
        pattern=pattern,
        limit=limit,
        activation=activation,
        preview_modifier=preview_modifier,
    )


def trigger(
    skill_id: str | SkillId,
    display_name: str,
    timing: str | EventPattern[Any],
    *,
    priority: int = 0,
    limit: OncePerTurn | OncePerPhase | OncePerGame | None = None,
    activation: TriggerActivation = TriggerActivation.OPTIONAL,
    preview_modifier: ModifierSpec | None = None,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Shorthand for a single-capability skill: mark an async trigger handler.

    A bare timing string/enum matches every occurrence of that window. Passing
    ``DAMAGE_BEFORE.where(...)`` or ``DAMAGE_AFTER.where(...)`` narrows the
    eligible owners before an opportunity or invocation is recorded. The
    predicate sees the actual skill owner's read-only ``BoundPlayer`` and the
    immutable typed event; the handler still receives a full invocation binding
    only after eligibility succeeds.

    With ``limit=OncePerTurn()``, ``limit=OncePerPhase()`` or
    ``limit=OncePerGame()`` a consumed commit counter suppresses later
    opportunities for that grant until its declared turn, phase or game scope
    expires. The handler must declare an accepted invocation through ``invoke``
    or ``commit_skill`` for the counter to be charged; declines and plain
    confirm do not charge.

    ``activation=TriggerActivation.MANDATORY`` commits the invocation before
    the handler body runs, without asking whether to activate. The handler may
    still make its own legal choices. Tags such as ``LOCKED`` never imply this
    declaration.

    ``preview_modifier`` can project an unconditional mandatory requirement for
    unbound response queries. It never applies an effect. The handler must apply
    the actual correction at its legal opportunity.

    Multi-capability skills use :class:`Skill` and its ``trigger`` method.
    """

    stable_id, name = _skill_identity(skill_id, display_name)
    capability = _trigger_capability(
        stable_id,
        name,
        timing,
        priority=priority,
        limit=limit,
        activation=activation,
        preview_modifier=preview_modifier,
    )

    def decorate(method: Callable[..., Any]) -> Callable[..., Any]:
        return _tag(method, capability)

    return decorate


def _view_as_capability(
    stable_id: SkillId | None, name: str, material_count: int | None
) -> _Capability:
    if material_count is not None and (type(material_count) is not int or material_count <= 0):
        raise ContentError(
            f"{stable_id or name}: view-as material_count must be a positive integer"
        )
    return _Capability("view_as", stable_id, name, material_count=material_count)


def view_as(
    skill_id: str | SkillId, display_name: str, *, material_count: int | None = None
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Shorthand for a single-capability skill: propose virtual cards."""

    stable_id, name = _skill_identity(skill_id, display_name)
    capability = _view_as_capability(stable_id, name, material_count)

    def decorate(method: Callable[..., Any]) -> Callable[..., Any]:
        return _tag(method, capability)

    return decorate


def _modifier_capability(stable_id: SkillId | None, name: str) -> _Capability:
    return _Capability("modifier", stable_id, name)


def modifier(
    skill_id: str | SkillId, display_name: str
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Shorthand for a static ``ModifierSpec`` declaration.

    The decorated zero-argument method runs once when the general is compiled;
    it receives no player proxy and is not a per-turn hook. Its result is frozen
    into content.
    """

    stable_id, name = _skill_identity(skill_id, display_name)
    capability = _modifier_capability(stable_id, name)

    def decorate(method: Callable[..., Any]) -> Callable[..., Any]:
        return _tag(method, capability)

    return decorate


def lose_health(amount: int) -> SelfResourceStep:
    """Direct loss for the owner, including any resulting dying settlement."""
    return SelfResourceStep("lose_health", amount)


def draw(count: int) -> SelfResourceStep:
    """Owner draws from the shared deck with the normal recycling rules."""
    return SelfResourceStep("draw_cards", count)


def _owner_step(
    name: str, step: SelfResourceStep
) -> tuple[str, Callable[[BoundPlayer], Coroutine[Any, Any, None]]]:
    if step.kind == "lose_health":
        label = f"失去{step.amount}点体力"

        async def pay(owner: BoundPlayer) -> None:
            await owner.lose_health(step.amount, message=f"{name}：{label}")

        return label, pay

    label = f"摸{'两' if step.amount == 2 else step.amount}张牌"

    async def take(owner: BoundPlayer) -> None:
        await owner.draw(step.amount, message=f"{name}：{label}")

    return label, take


def _active_capability(
    stable_id: SkillId | None,
    name: str,
    *,
    offer: str,
    when: Callable[[BoundPlayer], bool],
    parameters: SelectOwnCards | SelectionSpec[Any] | None,
    limit: OncePerTurn | OncePerPhase | OncePerGame | None,
) -> _Capability:
    label = _text(offer, "active offer label")
    if not callable(when):
        msg = f"active {name}: when must be a callable predicate"
        raise ContentError(msg)
    if parameters is not None and not isinstance(parameters, (SelectOwnCards, SelectionSpec)):
        msg = f"active {name}: parameters must be a SelectOwnCards or SelectionSpec declaration"
        raise ContentError(msg)
    if limit is not None and not isinstance(limit, (OncePerTurn, OncePerPhase, OncePerGame)):
        msg = f"active {name}: limit must be OncePerTurn, OncePerPhase, or OncePerGame"
        raise ContentError(msg)
    return _Capability(
        "active", stable_id, name, offer=label, when=when, parameters=parameters, limit=limit
    )


def active(
    skill_id: str | SkillId,
    display_name: str,
    *,
    offer: str,
    when: Callable[[BoundPlayer], bool],
    parameters: SelectOwnCards | SelectionSpec[Any] | None = None,
    limit: OncePerTurn | OncePerPhase | OncePerGame | None = None,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Shorthand for a single active capability with an explicit commit point.

    ``offer`` is the visible label and ``when`` a read-only predicate. Accepted
    activation charges a declared limit, records ``committed`` and enters the
    async bound-self handler. Multi-capability skills use :class:`Skill`.
    """

    stable_id, name = _skill_identity(skill_id, display_name)
    capability = _active_capability(
        stable_id,
        name,
        offer=offer,
        when=when,
        parameters=parameters,
        limit=limit,
    )

    def decorate(method: Callable[..., Any]) -> Callable[..., Any]:
        return _tag(method, capability)

    return decorate


def _response_rule_capability(
    stable_id: SkillId | None,
    name: str,
    *,
    layer: int,
    priority: int,
    effect: ResponseRuleOp,
    reason: str,
) -> _Capability:
    for label, value in (("layer", layer), ("priority", priority)):
        if isinstance(value, bool) or not isinstance(value, int):
            msg = f"response rule {name}: {label} must be an integer"
            raise ContentError(msg)
    if not isinstance(effect, ResponseRuleOp):
        msg = f"response rule {name}: effect must be a ResponseRuleOp"
        raise ContentError(msg)
    if not isinstance(reason, str):
        msg = f"response rule {name}: reason must be a string"
        raise ContentError(msg)
    return _Capability(
        "response_rule",
        stable_id,
        name,
        priority=priority,
        layer=layer,
        response_op=effect,
        reason=reason,
    )


def response_rule(
    skill_id: str | SkillId,
    display_name: str,
    *,
    layer: int = 0,
    priority: int = 0,
    effect: ResponseRuleOp = ResponseRuleOp.FORBID,
    reason: str = "",
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Declare a pure conditional response permission for a skill grant."""

    stable_id, name = _skill_identity(skill_id, display_name)
    capability = _response_rule_capability(
        stable_id,
        name,
        layer=layer,
        priority=priority,
        effect=effect,
        reason=reason,
    )

    def decorate(method: Callable[..., Any]) -> Callable[..., Any]:
        return _tag(method, capability)

    return decorate


def _response_assist_capability(
    stable_id: SkillId | None,
    name: str,
    *,
    names: Iterable[str],
    operations: Iterable[Any],
    provider_operation: Any = None,
    reason: str,
) -> _Capability:
    selected_names = frozenset(names)
    if not selected_names or any(
        not isinstance(card_name, str) or not card_name.strip() for card_name in selected_names
    ):
        msg = f"response assistance {name}: names must be one or more non-empty card names"
        raise ContentError(msg)
    selected_operations = frozenset(operations)
    if not selected_operations or any(
        not isinstance(operation, CardOperation) for operation in selected_operations
    ):
        msg = f"response assistance {name}: operations must be one or more CardOperation values"
        raise ContentError(msg)
    if provider_operation is not None and not isinstance(provider_operation, CardOperation):
        msg = f"response assistance {name}: provider_operation must be a CardOperation or None"
        raise ContentError(msg)
    if not isinstance(reason, str):
        msg = f"response assistance {name}: reason must be a string"
        raise ContentError(msg)
    return _Capability(
        "response_assist",
        stable_id,
        name,
        response_names=selected_names,
        response_operations=selected_operations,
        response_provider_operation=provider_operation,
        reason=reason,
    )


def response_assist(
    skill_id: str | SkillId,
    display_name: str,
    *,
    names: Iterable[str],
    operations: Iterable[Any],
    provider_operation: CardOperation | None = None,
    reason: str = "",
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Declare an optional skill that lets another player supply a response."""

    stable_id, name = _skill_identity(skill_id, display_name)
    capability = _response_assist_capability(
        stable_id,
        name,
        names=names,
        operations=operations,
        provider_operation=provider_operation,
        reason=reason,
    )

    def decorate(method: Callable[..., Any]) -> Callable[..., Any]:
        return _tag(method, capability)

    return decorate


def _target_rule_capability(
    stable_id: SkillId | None,
    name: str,
    *,
    layer: int,
    priority: int,
    effect: TargetRuleOp,
    reason: str,
) -> _Capability:
    for label, value in (("layer", layer), ("priority", priority)):
        if isinstance(value, bool) or not isinstance(value, int):
            msg = f"target rule {name}: {label} must be an integer"
            raise ContentError(msg)
    if not isinstance(effect, TargetRuleOp):
        msg = f"target rule {name}: effect must be a TargetRuleOp"
        raise ContentError(msg)
    if not isinstance(reason, str):
        msg = f"target rule {name}: reason must be a string"
        raise ContentError(msg)
    return _Capability(
        "target_rule",
        stable_id,
        name,
        priority=priority,
        layer=layer,
        target_op=effect,
        reason=reason,
    )


def target_rule(
    skill_id: str | SkillId,
    display_name: str,
    *,
    layer: int = 0,
    priority: int = 0,
    effect: TargetRuleOp = TargetRuleOp.FORBID,
    reason: str = "",
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Declare a pure conditional target-legality rule for a skill grant."""

    stable_id, name = _skill_identity(skill_id, display_name)
    capability = _target_rule_capability(
        stable_id,
        name,
        layer=layer,
        priority=priority,
        effect=effect,
        reason=reason,
    )

    def decorate(method: Callable[..., Any]) -> Callable[..., Any]:
        return _tag(method, capability)

    return decorate


def _recovery_rule_capability(
    stable_id: SkillId | None,
    name: str,
    *,
    layer: int,
    priority: int,
    bonus: int,
    reason: str,
) -> _Capability:
    for label, value in (("layer", layer), ("priority", priority), ("bonus", bonus)):
        if isinstance(value, bool) or not isinstance(value, int):
            msg = f"recovery rule {name}: {label} must be an integer"
            raise ContentError(msg)
    if not isinstance(reason, str):
        msg = f"recovery rule {name}: reason must be a string"
        raise ContentError(msg)
    return _Capability(
        "recovery_rule",
        stable_id,
        name,
        priority=priority,
        layer=layer,
        recovery_bonus=bonus,
        reason=reason,
    )


def recovery_rule(
    skill_id: str | SkillId,
    display_name: str,
    *,
    layer: int = 0,
    priority: int = 0,
    bonus: int = 0,
    reason: str = "",
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Declare a pure conditional additive correction to recovery."""

    stable_id, name = _skill_identity(skill_id, display_name)
    capability = _recovery_rule_capability(
        stable_id,
        name,
        layer=layer,
        priority=priority,
        bonus=bonus,
        reason=reason,
    )

    def decorate(method: Callable[..., Any]) -> Callable[..., Any]:
        return _tag(method, capability)

    return decorate


class Skill:
    """A named, documented author object that owns any number of capabilities.

    Declare one as a class attribute on a :class:`General`, then attach plain
    methods through ``@skill.trigger``, ``@skill.active``, ``@skill.modifier``
    or ``@skill.view_as``. The object is a mutable declaration builder only
    during class creation; ``General.compile()`` snapshots its metadata and
    ordered capabilities into an immutable :class:`SkillDef`.

    ``id`` may be an explicit stable SkillId/string; otherwise compilation
    derives ``<general id>.<attribute name>``. Tags are metadata, not an
    execution policy. One skill can combine capabilities, e.g. multiple
    triggers plus an active or conversion, without those capabilities calling
    each other.
    """

    def __init__(
        self,
        name: str,
        *,
        id: str | SkillId | None = None,
        description: str = "",
        tags: Iterable[SkillTag] = (),
    ) -> None:
        if not isinstance(name, str) or not name.strip():
            msg = "Skill needs a non-empty display name"
            raise ContentError(msg)
        stable_id: SkillId | None = None
        if id is not None:
            stable_id, _ = _skill_identity(id, name)
        if not isinstance(description, str):
            msg = f"skill {name}: description must be a string"
            raise ContentError(msg)
        try:
            declared_tags = tuple(tags)
        except TypeError as error:
            msg = f"skill {name}: tags must be an iterable of SkillTag"
            raise ContentError(msg) from error
        # Validate before building the set: StrEnum members compare equal to
        # plain strings, so deduplication would otherwise hide an invalid value.
        if any(not isinstance(tag, SkillTag) for tag in declared_tags):
            msg = f"skill {name}: tags may contain only SkillTag values"
            raise ContentError(msg)
        selected_tags = frozenset(declared_tags)
        self._display_name = name
        self._id = stable_id
        self._description = description
        self._tags = selected_tags
        self._parts: list[tuple[_Capability, Callable[..., Any]]] = []
        self._owner: type[Any] | None = None
        self._attribute: str | None = None
        self._bindings: set[tuple[type[Any], str]] = set()

    @property
    def name(self) -> str:
        return self._display_name

    @property
    def id(self) -> SkillId | None:
        """Explicit identity, or ``None`` until the declaration is compiled."""

        return self._id

    @property
    def description(self) -> str:
        return self._description

    @property
    def tags(self) -> frozenset[SkillTag]:
        return self._tags

    def __set_name__(self, owner: type[Any], name: str) -> None:
        self._bindings.add((owner, name))
        self._owner = owner
        self._attribute = name

    def _attach(self, raw: Callable[..., Any], capability: _Capability) -> Callable[..., Any]:
        if self._owner is not None:
            msg = f"{self._display_name}: capabilities must be attached while declaring the class"
            raise ContentError(msg)
        if not inspect.isfunction(raw):
            msg = f"{self._display_name}: capability decorators require a plain method"
            raise ContentError(msg)
        if hasattr(raw, _CAPABILITY_ATTRIBUTE) or hasattr(raw, _SKILL_BOUND_ATTRIBUTE):
            msg = f"{getattr(raw, '__name__', raw)}: a method can declare only one skill capability"
            raise ContentError(msg)
        setattr(raw, _SKILL_BOUND_ATTRIBUTE, self)
        self._parts.append((capability, raw))
        return raw

    def trigger(
        self,
        timing: str | EventPattern[Any],
        *,
        priority: int = 0,
        limit: OncePerTurn | OncePerPhase | OncePerGame | None = None,
        activation: TriggerActivation = TriggerActivation.OPTIONAL,
        preview_modifier: ModifierSpec | None = None,
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        capability = _trigger_capability(
            None,
            self._display_name,
            timing,
            priority=priority,
            limit=limit,
            activation=activation,
            preview_modifier=preview_modifier,
        )

        def decorate(raw: Callable[..., Any]) -> Callable[..., Any]:
            return self._attach(raw, capability)

        return decorate

    def modifier(self) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        capability = _modifier_capability(None, self._display_name)

        def decorate(raw: Callable[..., Any]) -> Callable[..., Any]:
            return self._attach(raw, capability)

        return decorate

    def view_as(
        self, *, material_count: int | None = None
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        """Declare fixed material count to enable the owner's view_as_hand."""
        capability = _view_as_capability(None, self._display_name, material_count)

        def decorate(raw: Callable[..., Any]) -> Callable[..., Any]:
            return self._attach(raw, capability)

        return decorate

    def response_rule(
        self,
        *,
        layer: int = 0,
        priority: int = 0,
        effect: ResponseRuleOp = ResponseRuleOp.FORBID,
        reason: str = "",
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        capability = _response_rule_capability(
            None,
            self._display_name,
            layer=layer,
            priority=priority,
            effect=effect,
            reason=reason,
        )

        def decorate(raw: Callable[..., Any]) -> Callable[..., Any]:
            return self._attach(raw, capability)

        return decorate

    def response_assist(
        self,
        *,
        names: Iterable[str],
        operations: Iterable[Any],
        provider_operation: CardOperation | None = None,
        reason: str = "",
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        capability = _response_assist_capability(
            None,
            self._display_name,
            names=names,
            operations=operations,
            provider_operation=provider_operation,
            reason=reason,
        )

        def decorate(raw: Callable[..., Any]) -> Callable[..., Any]:
            return self._attach(raw, capability)

        return decorate

    def target_rule(
        self,
        *,
        layer: int = 0,
        priority: int = 0,
        effect: TargetRuleOp = TargetRuleOp.FORBID,
        reason: str = "",
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        capability = _target_rule_capability(
            None,
            self._display_name,
            layer=layer,
            priority=priority,
            effect=effect,
            reason=reason,
        )

        def decorate(raw: Callable[..., Any]) -> Callable[..., Any]:
            return self._attach(raw, capability)

        return decorate

    def recovery_rule(
        self,
        *,
        layer: int = 0,
        priority: int = 0,
        bonus: int = 0,
        reason: str = "",
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        capability = _recovery_rule_capability(
            None,
            self._display_name,
            layer=layer,
            priority=priority,
            bonus=bonus,
            reason=reason,
        )

        def decorate(raw: Callable[..., Any]) -> Callable[..., Any]:
            return self._attach(raw, capability)

        return decorate

    def active(
        self,
        *,
        offer: str,
        when: Callable[[BoundPlayer], bool],
        parameters: SelectOwnCards | SelectionSpec[Any] | None = None,
        limit: OncePerTurn | OncePerPhase | OncePerGame | None = None,
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        capability = _active_capability(
            None,
            self._display_name,
            offer=offer,
            when=when,
            parameters=parameters,
            limit=limit,
        )

        def decorate(raw: Callable[..., Any]) -> Callable[..., Any]:
            return self._attach(raw, capability)

        return decorate

    def active_sequence(
        self,
        *steps: SelfResourceStep,
        key: str,
        when: Callable[[BoundPlayer], bool],
        limit: OncePerTurn | OncePerPhase | OncePerGame | None = None,
    ) -> Callable[[BoundPlayer], Coroutine[Any, Any, None]]:
        """Compile fixed owner steps to a normal committed active handler.

        Finish each nested settlement. A rescued owner continues, a dead
        owner stops. Conditions on intermediate results belong in @active.
        """
        name = self._display_name
        if not isinstance(key, str) or not key.isidentifier():
            raise ContentError(f"{name}: active_sequence key must be an identifier")
        if not steps:
            raise ContentError(f"{name}.{key}: active_sequence needs at least one step")
        for index, step in enumerate(steps, 1):
            if type(step) is not SelfResourceStep:
                raise ContentError(f"{name}.{key} step {index}: expected lose_health() or draw()")
        compiled = tuple(_owner_step(name, step) for step in steps)
        offer = f"{name}：" + "，然后".join(label for label, _ in compiled)
        capability = _active_capability(
            None,
            name,
            offer=offer,
            when=when,
            parameters=None,
            limit=limit,
        )

        async def sequence(self: BoundPlayer) -> None:
            for _, apply in compiled:
                if not self.alive:
                    return
                await apply(self)

        sequence.__name__ = key
        self._attach(sequence, replace(capability, steps=steps))
        return sequence

    def _compiled_parts(
        self, owner: type[Any], owner_id: str, attribute: str
    ) -> tuple[SkillId, list[tuple[_Capability, Callable[..., Any]]]]:
        if (
            self._bindings != {(owner, attribute)}
            or self._owner is not owner
            or self._attribute != attribute
        ):
            msg = (
                f"skill declaration {self._display_name!r} must be owned by exactly one "
                "General class attribute; do not reuse one Skill object"
            )
            raise ContentError(msg)
        stable_id = self._id
        if stable_id is None:
            stable_id = SkillId(f"{owner_id}.{attribute}")
        parts = [(replace(capability, skill_id=stable_id), raw) for capability, raw in self._parts]
        return stable_id, parts


class General:
    """Base class for a single-general extension unit.

    Subclasses declare ``id``, ``name``, ``faction`` and ``max_health`` and put
    all skill methods in the class body. Methods must not rely on mutable
    instance state; use runtime counters, marks, and events instead.
    """

    id: ClassVar[str] = ""
    name: ClassVar[str] = ""
    faction: ClassVar[str] = ""
    max_health: ClassVar[int] = 0
    gender: ClassVar[str | None] = None

    @classmethod
    def compile(cls) -> CompiledGeneral:
        """Compile this class into immutable content definitions."""

        if cls is General:
            msg = "General is an abstract authoring base and cannot be compiled"
            raise ContentError(msg)
        identifier = _text(cls.id, "general id")
        name = _text(cls.name, "general name")
        faction = _text(cls.faction, "general faction")
        if (
            isinstance(cls.max_health, bool)
            or not isinstance(cls.max_health, int)
            or cls.max_health <= 0
        ):
            msg = f"general {name}: max_health must be a positive integer"
            raise ContentError(msg)
        gender = cls.gender
        if gender is not None and gender not in {"male", "female"}:
            msg = f"general {name}: gender must be 'male', 'female' or None"
            raise ContentError(msg)

        builders: dict[SkillId, _SkillBuilder] = {}
        for method_name, raw in cls.__dict__.items():
            if isinstance(raw, Skill):
                stable_id, declared_parts = raw._compiled_parts(cls, identifier, method_name)
                builder = builders.get(stable_id)
                if builder is None:
                    builder = _SkillBuilder(
                        raw.name,
                        description=raw.description,
                        tags=raw.tags,
                        declared_by_skill_object=True,
                    )
                    builders[stable_id] = builder
                else:
                    if builder.display_name != raw.name:
                        msg = f"general {name}: skill {stable_id} has conflicting display names"
                        raise ContentError(msg)
                    if builder.declared_by_skill_object:
                        msg = f"general {name}: skill {stable_id} has multiple Skill declarations"
                        raise ContentError(msg)
                    # A standalone shorthand and a Skill object may contribute to
                    # the same id during migration; metadata comes from Skill.
                    builder.description = raw.description
                    builder.tags = raw.tags
                    builder.declared_by_skill_object = True
                builder.parts.extend(declared_parts)
                continue
            if not inspect.isfunction(raw):
                continue
            capability = getattr(raw, _CAPABILITY_ATTRIBUTE, None)
            if capability is None:
                continue
            if not isinstance(capability, _Capability) or capability.skill_id is None:
                msg = f"general {name}: malformed capability declaration on {method_name}"
                raise ContentError(msg)
            builder = builders.get(capability.skill_id)
            if builder is None:
                builder = _SkillBuilder(capability.display_name)
                builders[capability.skill_id] = builder
            elif builder.display_name != capability.display_name:
                msg = f"general {name}: skill {capability.skill_id} has conflicting display names"
                raise ContentError(msg)
            builder.parts.append((capability, raw))

        skills = tuple(
            _compile_skill(name, skill_id, builder) for skill_id, builder in builders.items()
        )
        definition = GeneralDef(
            id=identifier,
            name=name,
            faction=faction,
            max_health=cls.max_health,
            skills=tuple(skill.id for skill in skills),
            initial_skills=tuple(skill.id for skill in skills),
            gender=gender,
        )
        return CompiledGeneral(definition=definition, skills=skills)


def _bound_self(raw: Callable[..., Any], fail: Callable[[str], ContentError]) -> None:
    first = next(iter(inspect.signature(raw).parameters.values()))
    if first.annotation not in {"BoundPlayer", BoundPlayer}:
        raise fail("a general capability method needs a BoundPlayer self annotation")


def _usage_limit(
    limit: OncePerTurn | OncePerPhase | OncePerGame | None,
) -> tuple[str | None, Literal["turn", "phase", "game"]]:
    if isinstance(limit, OncePerTurn):
        return ONCE_PER_TURN_COUNTER, "turn"
    if isinstance(limit, OncePerPhase):
        return ONCE_PER_PHASE_COUNTER, "phase"
    if isinstance(limit, OncePerGame):
        return ONCE_PER_GAME_COUNTER, "game"
    return None, "turn"


def _trigger_handler(
    raw: Callable[..., Any],
    skill: SkillId,
    limit: OncePerTurn | OncePerPhase | OncePerGame | None = None,
    activation: TriggerActivation = TriggerActivation.OPTIONAL,
    pattern: EventPattern[Any] | None = None,
) -> TriggerHandler:
    usage_counter, usage_scope = _usage_limit(limit)

    def prepare(
        runtime: Any, event: Any, player: PlayerId, instance: int | None
    ) -> Coroutine[Any, Any, None]:
        scope = runtime.current_invocation
        if (
            instance is None
            or scope is None
            or scope.id != runtime.current_invocation_id
            or scope.skill != skill
            or scope.owner != player
            or scope.instance != instance
        ):
            msg = f"trigger {skill} was not entered through an engine invocation scope"
            raise ContentError(msg)
        ctx = SkillContext(
            wrap_runtime_context(runtime),
            owner=player,
            skill=skill,
            instance=instance,
            invocation=scope.id,
            usage_counter=usage_counter,
            usage_scope=usage_scope,
        )
        # Editing windows deliberately expose the domain capability rather
        # than the predicate's immutable snapshot (notably DamageEditor).
        # Other patterns must deliver the same fact type as their predicate.
        payload: Any = typed_window(event, state=runtime.state)
        if payload is None:
            payload = event if pattern is None else pattern.decode(event)
        actor = BoundPlayer(PlayerRef(player), ctx)

        async def execute() -> None:
            if activation is TriggerActivation.MANDATORY:
                await ctx.commit_skill()
            await raw(actor, payload)

        return execute()

    async def handle(runtime: Any, event: Any, player: PlayerId, instance: int | None) -> None:
        await prepare(runtime, event, player, instance)

    cast(Any, handle).__sgs_bound_author_handler__ = True
    cast(Any, handle).__sgs_driver_frame__ = prepare
    return handle


def _view_provider(
    raw: Callable[..., Any], skill: SkillId, material_count: int | None
) -> ViewAsProvider:
    def provider(
        state: Any,
        player: PlayerId,
        instance: int,
        use: str,
        view_as_context: ViewAsContext | None = None,
    ) -> Iterable[VirtualCard]:
        binding = ReadOnlySkillContext(
            state,
            owner=player,
            skill=skill,
            instance=instance,
            view_as_context=view_as_context,
            view_as_hand=(
                None
                if material_count is None
                else state.hand(player)
                + (view_as_context.storage_for(player) if view_as_context is not None else ())
            ),
        )
        actor = BoundPlayer(PlayerRef(player), binding)
        for proposed in raw(actor, use):
            if not isinstance(proposed, VirtualCard):
                msg = f"view-as provider for {skill} returned a non-VirtualCard value"
                raise ContentError(msg)
            if proposed.material_count is not None and proposed.material_count != material_count:
                raise ContentError(f"{skill}: declare material_count on the view-as provider")
            if material_count is not None and len(proposed.materials) != material_count:
                raise ContentError(
                    f"{skill}: view-as expected {material_count} materials for {proposed.name}, "
                    f"got {len(proposed.materials)}"
                )
            yield VirtualCard(
                name=proposed.name,
                material_count=material_count,
                materials=proposed.materials,
                use=proposed.use,
                source_skill=skill,
                source_instance=instance,
                effective_face=proposed.effective_face,
                permission=proposed.permission,
                rule_effects=proposed.rule_effects,
            )

    return provider


def _response_rule_provider(raw: Callable[..., Any], skill: SkillId) -> ResponseRuleProvider:
    def provider(state: Any, player: PlayerId, instance: int, query: ResponseQuery) -> bool:
        binding = ReadOnlySkillContext(state, owner=player, skill=skill, instance=instance)
        if not binding.open:
            return False
        return bool(raw(BoundPlayer(PlayerRef(player), binding), query))

    return provider


def _response_assist_provider(raw: Callable[..., Any], skill: SkillId) -> ResponseAssistProvider:
    def provider(
        state: Any,
        owner: PlayerId,
        instance: int,
        provider_player: PlayerId,
        request: CardRequest,
    ) -> bool:
        owner_binding = ReadOnlySkillContext(state, owner=owner, skill=skill, instance=instance)
        if not owner_binding.open:
            return False
        return bool(
            raw(
                BoundPlayer(PlayerRef(owner), owner_binding),
                BoundPlayer(PlayerRef(provider_player), owner_binding),
                request,
            )
        )

    return provider


def _target_rule_provider(raw: Callable[..., Any], skill: SkillId) -> TargetRuleProvider:
    def provider(state: Any, player: PlayerId, instance: int, query: TargetQuery) -> bool:
        binding = ReadOnlySkillContext(state, owner=player, skill=skill, instance=instance)
        if not binding.open:
            return False
        return bool(raw(BoundPlayer(PlayerRef(player), binding), query))

    return provider


def _recovery_rule_provider(raw: Callable[..., Any], skill: SkillId) -> RecoveryRuleProvider:
    def provider(state: Any, player: PlayerId, instance: int, query: RecoveryQuery) -> bool:
        binding = ReadOnlySkillContext(state, owner=player, skill=skill, instance=instance)
        if not binding.open:
            return False
        return bool(raw(BoundPlayer(PlayerRef(player), binding), query))

    return provider


def _owned_cards(
    state: Any, player: PlayerId, spec: SelectOwnCards
) -> list[tuple[CardId, CardZone]]:
    available: list[tuple[CardId, CardZone]] = []
    for zone in (CardZone.HAND, CardZone.EQUIPMENT):
        if zone in spec.zones:
            owned = state.cards_in(ZoneRef(ZoneKind(zone.value), player))
            available.extend((card, zone) for card in owned)
    return available


async def _select_active_parameters(
    runtime: Any, player: PlayerId, skill: SkillId, spec: SelectOwnCards
) -> SelectedCards | None:
    """Ask one pre-commit decision using only currently owned card options."""

    state = runtime.state
    if player not in state.players or not state.players[player].alive:
        msg = f"active {skill} needs a living owner to select parameters"
        raise RuleViolation(msg)
    available = _owned_cards(state, player, spec)
    if len(available) < spec.minimum:
        msg = f"active {skill} needs at least {spec.minimum} selectable owned cards"
        raise RuleViolation(msg)
    maximum = len(available) if spec.maximum is None else min(spec.maximum, len(available))
    options = tuple(
        select_card_option(
            describe(state.cards[card]),
            (card, zone),
            state=state,
            card=card,
            observer=player,
            visibility="own",
            intent="select",
        )
        for card, zone in available
    )
    choice: Choice[Any] = Subset(
        spec.prompt, Options(spec.options_prompt, options), minimum=spec.minimum, maximum=maximum
    )
    if spec.optional:
        choice = Optional(
            spec.prompt,
            Subset(
                spec.options_prompt,
                Options(spec.options_prompt, options),
                minimum=spec.minimum,
                maximum=maximum,
            ),
        )
    chosen: Any = await wrap_runtime_context(runtime).choose(
        player, choice, reason=f"{skill}/{spec.key}", source_skill=skill
    )
    if chosen is None:
        if not spec.optional:
            msg = "a required active parameter decision cannot be declined"
            raise RuleViolation(msg)
        return None
    if not isinstance(chosen, tuple):
        msg = "active card parameters must decode to a tuple"
        raise RuleViolation(msg)
    origins = dict(available)
    cards: list[CardId] = []
    zones: list[CardZone] = []
    for item in chosen:
        if (
            not isinstance(item, tuple)
            or len(item) != 2
            or item[0] not in origins
            or origins[item[0]] != item[1]
        ):
            msg = "active parameters contain a card or origin that was not offered"
            raise RuleViolation(msg)
        card, zone = item
        cards.append(card)
        zones.append(zone)
    if not spec.minimum <= len(cards) <= maximum or len(set(cards)) != len(cards):
        msg = "active parameters no longer satisfy the declared card bounds"
        raise RuleViolation(msg)
    return SelectedCards(tuple(cards), tuple(zones))


def _active_spec(
    raw: Callable[..., Any],
    skill: SkillId,
    *,
    offer: str,
    when: Callable[[BoundPlayer], bool],
    parameters: SelectOwnCards | SelectionSpec[Any] | None,
    limit: OncePerTurn | OncePerPhase | OncePerGame | None,
    steps: tuple[SelfResourceStep, ...],
) -> ActiveSpec:
    key = str(getattr(raw, "__name__", "activate"))
    counter, counter_scope = _usage_limit(limit)

    def available(runtime: Any, player: PlayerId, instance: int) -> bool:
        binding = ReadOnlySkillContext(
            runtime.state,
            owner=player,
            skill=skill,
            instance=instance,
            runtime=runtime,
        )
        if (
            not binding.open
            or not runtime.state.players[player].alive
            or runtime.state.players[player].health <= 0
        ):
            return False
        if counter is not None and runtime.counter(player, instance, counter) != 0:
            return False
        if not when(BoundPlayer(PlayerRef(player), binding)):
            return False
        if isinstance(parameters, SelectOwnCards):
            return len(_owned_cards(runtime.state, player, parameters)) >= parameters.minimum
        if isinstance(parameters, SelectionSpec):
            return selection_available(
                runtime.state,
                actor=player,
                spec=parameters,
                skill=skill,
                instance=instance,
                runtime=runtime,
            )
        return True

    def enumerate_offers(runtime: Any, player: PlayerId, instance: int) -> Iterable[ActiveRequest]:
        if not available(runtime, player, instance):
            return ()
        return (ActiveRequest(key, offer, steps=steps),)

    async def execute(runtime: Any, player: PlayerId, instance: int, chosen: ActiveRequest) -> None:
        del chosen
        if not available(runtime, player, instance):
            msg = f"active {skill} is no longer available"
            raise RuleViolation(msg)
        selected: SelectedCards | tuple[Any, ...] | None = None
        if isinstance(parameters, SelectOwnCards):
            selected = await _select_active_parameters(runtime, player, skill, parameters)
            if selected is None:
                await runtime.record_declined_invocation_effect(
                    skill=skill, owner=player, instance=instance
                )
                return
        elif isinstance(parameters, SelectionSpec):
            selected = await resolve_selection(
                wrap_runtime_context(runtime),
                player,
                parameters,
                reason=f"{skill}/{parameters.key}",
                source_skill=skill,
                grant=(skill, instance),
            )
            if selected is None:
                await runtime.record_declined_invocation_effect(
                    skill=skill, owner=player, instance=instance
                )
                return
        if counter is not None and runtime.counter(player, instance, counter) != 0:
            msg = f"active {skill} has already consumed its usage limit"
            raise RuleViolation(msg)

        async def run_handler(scope: Any) -> None:
            ctx = SkillContext(
                wrap_runtime_context(runtime),
                owner=player,
                skill=skill,
                instance=instance,
                invocation=scope.id,
            )
            actor = BoundPlayer(PlayerRef(player), ctx)
            if parameters is None:
                await raw(actor)
            else:
                await raw(actor, selected)

        await runtime.run_committed_invocation_effect(
            skill=skill,
            owner=player,
            instance=instance,
            counter=counter,
            counter_scope=counter_scope,
            run_handler=run_handler,
        )

    return ActiveSpec(enumerate_offers, execute)


def _compile_skill(general_name: str, skill_id: SkillId, builder: _SkillBuilder) -> SkillDef:
    capabilities: list[SkillCapability] = []
    view: ViewAsProvider | None = None
    active_spec: ActiveSpec | None = None
    label = f"general {general_name}, skill {skill_id}"

    def fail(detail: str) -> ContentError:
        return ContentError(f"{label}: {detail}")

    for capability, raw in builder.parts:
        part = capability.part
        if part == "trigger":
            if not inspect.iscoroutinefunction(raw):
                raise fail("a trigger handler must be async")
            _bound_self(raw, fail)
            if len(inspect.signature(raw).parameters) != 2:
                raise fail("a trigger handler must accept (self: BoundPlayer, event)")
            counter, counter_scope = _usage_limit(capability.limit)
            capabilities.append(
                TriggerSpec(
                    capability.timing,
                    capability.priority,
                    _trigger_handler(
                        raw,
                        skill_id,
                        capability.limit,
                        capability.activation,
                        pattern=capability.pattern,
                    ),
                    capability.pattern,
                    counter,
                    counter_scope,
                    capability.activation,
                    capability.preview_modifier,
                )
            )
        elif part == "view_as":
            if inspect.iscoroutinefunction(raw):
                raise fail("a view-as provider must be synchronous")
            _bound_self(raw, fail)
            if len(inspect.signature(raw).parameters) != 2:
                raise fail("a view-as provider must accept (self: BoundPlayer, use)")
            if view is not None:
                raise fail("only one view-as method is allowed per skill")
            view = _view_provider(raw, skill_id, capability.material_count)
            capabilities.append(ViewAsCapability(view, capability.material_count))
        elif part == "modifier":
            if inspect.iscoroutinefunction(raw):
                raise fail("a modifier declaration must be synchronous")
            if inspect.signature(raw).parameters:
                raise fail("a modifier declaration must be a zero-argument method")
            try:
                produced = raw()
            except Exception as error:
                raise fail(f"modifier declaration raised {error!r}") from error
            items: tuple[object, ...]
            if isinstance(produced, ModifierSpec):
                items = (produced,)
            else:
                try:
                    items = tuple(produced)
                except TypeError as error:
                    raise fail(
                        "modifier method must return ModifierSpec or an iterable of them"
                    ) from error
            for item in items:
                if not isinstance(item, ModifierSpec):
                    raise fail("modifier method returned a non-ModifierSpec value")
                capabilities.append(item)
        elif part == "response_rule":
            if inspect.iscoroutinefunction(raw):
                raise fail("a response-rule predicate must be synchronous")
            _bound_self(raw, fail)
            parameters = list(inspect.signature(raw).parameters.values())
            if len(parameters) != 2:
                raise fail("a response-rule predicate must accept (self: BoundPlayer, query)")
            annotation = parameters[1].annotation
            if annotation not in {"ResponseQuery", ResponseQuery}:
                raise fail("a response-rule predicate must annotate query: ResponseQuery")
            if capability.response_op is None:
                raise fail("a response-rule declaration needs a ResponseRuleOp")
            capabilities.append(
                ResponseRuleSpec(
                    layer=capability.layer,
                    priority=capability.priority,
                    op=capability.response_op,
                    reason=capability.reason,
                    when=_response_rule_provider(raw, skill_id),
                )
            )
        elif part == "response_assist":
            if inspect.iscoroutinefunction(raw):
                raise fail("a response-assistance predicate must be synchronous")
            _bound_self(raw, fail)
            parameters = list(inspect.signature(raw).parameters.values())
            if len(parameters) != 3:
                raise fail(
                    "a response-assistance predicate must accept "
                    "(self: BoundPlayer, helper: BoundPlayer, request: CardRequest)"
                )
            if parameters[1].annotation not in {"BoundPlayer", BoundPlayer}:
                raise fail("a response-assistance helper must annotate helper: BoundPlayer")
            if parameters[2].annotation not in {"CardRequest", CardRequest}:
                raise fail("a response-assistance predicate must annotate request: CardRequest")
            if not capability.response_names or not capability.response_operations:
                raise fail("a response-assistance declaration needs names and operations")
            capabilities.append(
                ResponseAssistSpec(
                    names=capability.response_names,
                    operations=capability.response_operations,
                    provider_operation=capability.response_provider_operation,
                    reason=capability.reason,
                    when=_response_assist_provider(raw, skill_id),
                )
            )
        elif part == "target_rule":
            if inspect.iscoroutinefunction(raw):
                raise fail("a target-rule predicate must be synchronous")
            _bound_self(raw, fail)
            parameters = list(inspect.signature(raw).parameters.values())
            if len(parameters) != 2:
                raise fail("a target-rule predicate must accept (self: BoundPlayer, query)")
            annotation = parameters[1].annotation
            if annotation not in {"TargetQuery", TargetQuery}:
                raise fail("a target-rule predicate must annotate query: TargetQuery")
            if capability.target_op is None:
                raise fail("a target-rule declaration needs a TargetRuleOp")
            capabilities.append(
                TargetRuleSpec(
                    layer=capability.layer,
                    priority=capability.priority,
                    op=capability.target_op,
                    reason=capability.reason,
                    when=_target_rule_provider(raw, skill_id),
                )
            )
        elif part == "recovery_rule":
            if inspect.iscoroutinefunction(raw):
                raise fail("a recovery-rule predicate must be synchronous")
            _bound_self(raw, fail)
            parameters = list(inspect.signature(raw).parameters.values())
            if len(parameters) != 2:
                raise fail("a recovery-rule predicate must accept (self: BoundPlayer, query)")
            annotation = parameters[1].annotation
            if annotation not in {"RecoveryQuery", RecoveryQuery}:
                raise fail("a recovery-rule predicate must annotate query: RecoveryQuery")
            capabilities.append(
                RecoveryRuleSpec(
                    layer=capability.layer,
                    priority=capability.priority,
                    bonus=capability.recovery_bonus,
                    reason=capability.reason,
                    when=_recovery_rule_provider(raw, skill_id),
                )
            )
        elif part == "active":
            if not inspect.iscoroutinefunction(raw):
                raise fail("an active skill handler must be async")
            _bound_self(raw, fail)
            expected = 2 if capability.parameters is not None else 1
            parameters = list(inspect.signature(raw).parameters.values())
            if len(parameters) != expected:
                raise fail("an active handler must accept (self) or (self, selected: ...)")
            if isinstance(capability.parameters, SelectOwnCards) and parameters[
                1
            ].annotation not in {
                "SelectedCards",
                SelectedCards,
            }:
                raise fail("a SelectOwnCards active handler must annotate selected: SelectedCards")
            if isinstance(capability.parameters, SelectionSpec):
                annotation = parameters[1].annotation
                annotated_tuple = annotation is tuple or (
                    isinstance(annotation, str) and re.fullmatch(r"tuple\[.+\]", annotation)
                )
                if not annotated_tuple:
                    raise fail(
                        "a SelectionSpec active handler must annotate selected as a tuple[...]"
                    )
            if active_spec is not None:
                raise fail("only one active method is allowed per skill")
            if capability.when is None:
                raise fail("an active declaration needs an availability predicate")
            active_spec = _active_spec(
                raw,
                skill_id,
                offer=capability.offer,
                steps=capability.steps,
                when=capability.when,
                parameters=capability.parameters,
                limit=capability.limit,
            )
            capabilities.append(active_spec)
        else:
            raise fail(f"unknown capability {part!r}")

    if not capabilities:
        raise fail("skill declares no behaviour")
    if SkillTag.AWAKENING in builder.tags:
        triggers = [item for item in capabilities if isinstance(item, TriggerSpec)]
        if not triggers:
            raise fail("an awakening skill needs at least one trigger capability")
        if any(
            item.activation is not TriggerActivation.MANDATORY
            or item.counter != ONCE_PER_GAME_COUNTER
            for item in triggers
        ):
            raise fail(
                "awakening triggers must declare TriggerActivation.MANDATORY and OncePerGame()"
            )
    return SkillDef(
        id=skill_id,
        display_name=builder.display_name,
        description=builder.description,
        tags=builder.tags,
        capabilities=tuple(capabilities),
    )
