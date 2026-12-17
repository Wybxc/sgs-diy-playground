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
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, ClassVar

from sgs.contracts.choice import Choice, ChoiceOption, Optional, Options, Subset
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.engine.events import TriggerHandler
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain.cards import describe
from sgs.rules.domain.context import RuleContext
from sgs.rules.domain.damage import typed_window
from sgs.rules.domain.errors import RuleViolation
from sgs.rules.domain.patterns import EventPattern
from sgs.rules.domain.player import BoundPlayer, PlayerRef
from sgs.rules.domain.skill import ReadOnlySkillContext, SkillContext

from .content import ContentError
from .types import (
    ONCE_PER_TURN_COUNTER,
    ActiveRequest,
    ActiveSpec,
    CardZone,
    GeneralDef,
    ModifierSpec,
    OncePerTurn,
    SelectedCards,
    SelectOwnCards,
    SkillDef,
    TriggerSpec,
    ViewAsProvider,
    VirtualCard,
)

_CAPABILITY_ATTRIBUTE = "__sgs_general_capability__"


@dataclass(frozen=True, slots=True)
class _Capability:
    part: str
    skill_id: SkillId
    display_name: str
    timing: str = ""
    priority: int = 0
    pattern: EventPattern[Any] | None = None
    offer: str = ""
    when: Callable[[BoundPlayer], bool] | None = None
    parameters: SelectOwnCards | None = None
    limit: OncePerTurn | None = None


@dataclass(slots=True)
class _SkillBuilder:
    display_name: str
    parts: list[tuple[_Capability, Callable[..., Any]]] = field(default_factory=list)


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
    if hasattr(method, _CAPABILITY_ATTRIBUTE):
        msg = f"{method.__name__}: a method can declare only one skill capability"
        raise ContentError(msg)
    setattr(method, _CAPABILITY_ATTRIBUTE, capability)
    return method


def trigger(
    skill_id: str | SkillId,
    display_name: str,
    timing: str | EventPattern[Any],
    *,
    priority: int = 0,
    limit: OncePerTurn | None = None,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Mark an async method as a trigger handler for a timing or typed pattern.

    A bare timing string/enum matches every occurrence of that window. Passing
    ``DAMAGE_BEFORE.where(...)`` or ``DAMAGE_AFTER.where(...)`` narrows the
    eligible owners before an opportunity or invocation is recorded. The
    predicate sees the actual skill owner's read-only ``BoundPlayer`` and the
    immutable typed event; the handler still receives a full invocation binding
    only after eligibility succeeds.

    With ``limit=OncePerTurn()`` a consumed commit counter suppresses later
    opportunities for that grant until the turn loop resets it. The handler
    must declare an accepted invocation through ``invoke`` or ``commit_skill``
    for the counter to be charged; declines and plain confirm do not charge.
    """

    stable_id, name = _skill_identity(skill_id, display_name)
    if isinstance(timing, EventPattern):
        event_timing = timing.timing
        pattern: EventPattern[Any] | None = timing
    else:
        event_timing = _text(timing, "trigger timing")
        pattern = None
    if isinstance(priority, bool) or not isinstance(priority, int):
        msg = f"trigger {name}: priority must be an integer"
        raise ContentError(msg)
    if limit is not None and not isinstance(limit, OncePerTurn):
        msg = f"trigger {name}: limit must be an OncePerTurn declaration"
        raise ContentError(msg)
    capability = _Capability(
        "trigger",
        stable_id,
        name,
        timing=event_timing,
        priority=priority,
        pattern=pattern,
        limit=limit,
    )

    def decorate(method: Callable[..., Any]) -> Callable[..., Any]:
        return _tag(method, capability)

    return decorate


def view_as(
    skill_id: str | SkillId, display_name: str
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Mark a method returning proposed :class:`VirtualCard` values."""

    stable_id, name = _skill_identity(skill_id, display_name)
    capability = _Capability("view_as", stable_id, name)

    def decorate(method: Callable[..., Any]) -> Callable[..., Any]:
        return _tag(method, capability)

    return decorate


def modifier(
    skill_id: str | SkillId, display_name: str
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Declare static ``ModifierSpec`` value(s) through a zero-argument method.

    The declaration runs once when the general is compiled; it receives no
    player proxy and is not a per-turn hook. Its result is frozen into content.
    """

    stable_id, name = _skill_identity(skill_id, display_name)
    capability = _Capability("modifier", stable_id, name)

    def decorate(method: Callable[..., Any]) -> Callable[..., Any]:
        return _tag(method, capability)

    return decorate


def active(
    skill_id: str | SkillId,
    display_name: str,
    *,
    offer: str,
    when: Callable[[BoundPlayer], bool],
    parameters: SelectOwnCards | None = None,
    limit: OncePerTurn | None = None,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Declare one bound-self active capability with an explicit commit point.

    ``offer`` is the player-visible label and ``when`` is a synchronous
    availability predicate over a read-only :class:`BoundPlayer`. With
    ``parameters`` the runtime asks one pre-commit question; without them the
    chosen offered action is already the activation. Accepted activation
    records ``committed`` and charges any declared limit before entering the
    async bound-self handler. There is no separate legacy offers/execute pair.
    """

    stable_id, name = _skill_identity(skill_id, display_name)
    label = _text(offer, "active offer label")
    if not callable(when):
        msg = f"active {name}: when must be a callable predicate"
        raise ContentError(msg)
    if parameters is not None and not isinstance(parameters, SelectOwnCards):
        msg = f"active {name}: parameters must be a SelectOwnCards declaration"
        raise ContentError(msg)
    if limit is not None and not isinstance(limit, OncePerTurn):
        msg = f"active {name}: limit must be an OncePerTurn declaration"
        raise ContentError(msg)
    capability = _Capability(
        "active", stable_id, name, offer=label, when=when, parameters=parameters, limit=limit
    )

    def decorate(method: Callable[..., Any]) -> Callable[..., Any]:
        return _tag(method, capability)

    return decorate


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

        builders: dict[SkillId, _SkillBuilder] = {}
        for method_name, raw in cls.__dict__.items():
            if not inspect.isfunction(raw):
                continue
            capability = getattr(raw, _CAPABILITY_ATTRIBUTE, None)
            if capability is None:
                continue
            if not isinstance(capability, _Capability):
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
        )
        return CompiledGeneral(definition=definition, skills=skills)


def _bound_self(raw: Callable[..., Any], fail: Callable[[str], ContentError]) -> None:
    first = next(iter(inspect.signature(raw).parameters.values()))
    if first.annotation not in {"BoundPlayer", BoundPlayer}:
        raise fail("a general capability method needs a BoundPlayer self annotation")


def _trigger_handler(
    raw: Callable[..., Any], skill: SkillId, limit: OncePerTurn | None = None
) -> TriggerHandler:
    usage_counter = None if limit is None else ONCE_PER_TURN_COUNTER

    async def handle(runtime: Any, event: Any, player: PlayerId, instance: int | None) -> None:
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
            RuleContext.wrap(runtime),
            owner=player,
            skill=skill,
            instance=instance,
            invocation=scope.id,
            usage_counter=usage_counter,
        )
        typed = typed_window(event)
        payload = event if typed is None else typed
        await raw(BoundPlayer(PlayerRef(player), ctx), payload)

    return handle


def _view_provider(raw: Callable[..., Any], skill: SkillId) -> ViewAsProvider:
    def provider(state: Any, player: PlayerId, instance: int, use: str) -> Iterable[VirtualCard]:
        binding = ReadOnlySkillContext(state, owner=player, skill=skill, instance=instance)
        actor = BoundPlayer(PlayerRef(player), binding)
        for proposed in raw(actor, use):
            if not isinstance(proposed, VirtualCard):
                msg = f"view-as provider for {skill} returned a non-VirtualCard value"
                raise ContentError(msg)
            yield VirtualCard(
                name=proposed.name,
                materials=proposed.materials,
                use=proposed.use,
                source_skill=skill,
                source_instance=instance,
            )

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
        ChoiceOption(describe(state.cards[card]), (card, zone)) for card, zone in available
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
    chosen: Any = await RuleContext.wrap(runtime).choose(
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
    parameters: SelectOwnCards | None,
    limit: OncePerTurn | None,
) -> ActiveSpec:
    key = str(getattr(raw, "__name__", "activate"))

    def available(runtime: Any, player: PlayerId, instance: int) -> bool:
        binding = ReadOnlySkillContext(runtime.state, owner=player, skill=skill, instance=instance)
        if not binding.open or not runtime.state.players[player].alive:
            return False
        if limit is not None and runtime.counter(player, instance, ONCE_PER_TURN_COUNTER) != 0:
            return False
        if not when(BoundPlayer(PlayerRef(player), binding)):
            return False
        return (
            parameters is None
            or len(_owned_cards(runtime.state, player, parameters)) >= parameters.minimum
        )

    def enumerate_offers(runtime: Any, player: PlayerId, instance: int) -> Iterable[ActiveRequest]:
        if not available(runtime, player, instance):
            return ()
        return (ActiveRequest(key, offer),)

    async def execute(runtime: Any, player: PlayerId, instance: int, chosen: ActiveRequest) -> None:
        del chosen
        if not available(runtime, player, instance):
            msg = f"active {skill} is no longer available"
            raise RuleViolation(msg)
        selected: SelectedCards | None = None
        if parameters is not None:
            selected = await _select_active_parameters(runtime, player, skill, parameters)
            if selected is None:
                runtime.record_declined_invocation(skill=skill, owner=player, instance=instance)
                return
        if limit is not None and runtime.counter(player, instance, ONCE_PER_TURN_COUNTER) != 0:
            msg = f"active {skill} has already been committed this turn"
            raise RuleViolation(msg)
        counter = None if limit is None else ONCE_PER_TURN_COUNTER
        async with runtime.committed_invocation(
            skill=skill, owner=player, instance=instance, counter=counter
        ) as scope:
            ctx = SkillContext(
                RuleContext.wrap(runtime),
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

    return ActiveSpec(enumerate_offers, execute)


def _compile_skill(general_name: str, skill_id: SkillId, builder: _SkillBuilder) -> SkillDef:
    triggers: list[TriggerSpec] = []
    modifiers: list[ModifierSpec] = []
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
            triggers.append(
                TriggerSpec(
                    capability.timing,
                    capability.priority,
                    _trigger_handler(raw, skill_id, capability.limit),
                    capability.pattern,
                    None if capability.limit is None else ONCE_PER_TURN_COUNTER,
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
            view = _view_provider(raw, skill_id)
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
                modifiers.append(item)
        elif part == "active":
            if not inspect.iscoroutinefunction(raw):
                raise fail("an active skill handler must be async")
            _bound_self(raw, fail)
            expected = 2 if capability.parameters is not None else 1
            parameters = list(inspect.signature(raw).parameters.values())
            if len(parameters) != expected:
                raise fail(
                    "an active handler must accept (self) or (self, selected: SelectedCards)"
                )
            if capability.parameters is not None and parameters[1].annotation not in {
                "SelectedCards",
                SelectedCards,
            }:
                raise fail("a parameterized active handler must annotate selected: SelectedCards")
            if active_spec is not None:
                raise fail("only one active method is allowed per skill")
            if capability.when is None:
                raise fail("an active declaration needs an availability predicate")
            active_spec = _active_spec(
                raw,
                skill_id,
                offer=capability.offer,
                when=capability.when,
                parameters=capability.parameters,
                limit=capability.limit,
            )
        else:
            raise fail(f"unknown capability {part!r}")

    if not triggers and not modifiers and view is None and active_spec is None:
        raise fail("skill declares no behaviour")
    return SkillDef(
        id=skill_id,
        display_name=builder.display_name,
        triggers=tuple(triggers),
        modifiers=tuple(modifiers),
        view_as=view,
        active=active_spec,
    )
