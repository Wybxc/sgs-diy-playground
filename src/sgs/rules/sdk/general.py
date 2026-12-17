"""Class-based authoring API for one general and all of its skills.

A general is one ``General`` subclass. Its metadata are class attributes and
each capability of each skill is a decorated method on that same class::

    class XiahouDun(General):
        id = "standard.xia_hou_dun"
        name = "夏侯惇"
        faction = "wei"
        max_health = 4

        @trigger(GANGLIE, "刚烈", "damage.after")
        async def ganglie(self, ctx: SkillContext, event: Damage):
            # ctx.owner, ctx.skill, ctx.instance and ctx.invocation are bound.
            # ctx.damage(...) and ctx.choose(...) attribute to this skill.
            ...

The class is a declarative content unit, not a live game object. Compiling it
produces immutable ``GeneralDef``/``SkillDef`` values. Game state belongs to the
runtime; captured skill instances are only method-binding shells.

Plain strings are used for faction/labels to avoid coupling the SDK to a
particular ruleset's presentation conventions. This API defines structure,
not official skill semantics or a security boundary.
"""

from __future__ import annotations

import inspect
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, ClassVar

from sgs.contracts.ids import PlayerId, SkillId
from sgs.engine.events import TriggerHandler
from sgs.rules.domain.context import RuleContext
from sgs.rules.domain.damage import typed_window
from sgs.rules.domain.player import BoundPlayer, PlayerRef
from sgs.rules.domain.skill import SkillContext
from sgs.rules.domain.view import ViewContext

from .content import ContentError
from .types import (
    ActiveOffer,
    ActiveSpec,
    GeneralDef,
    ModifierSpec,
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


@dataclass(slots=True)
class _SkillBuilder:
    display_name: str
    parts: list[tuple[_Capability, Callable[..., Any], Callable[..., Any]]] = field(
        default_factory=list
    )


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
    timing: str,
    *,
    priority: int = 0,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Mark an async method as a trigger handler for ``timing``."""

    stable_id, name = _skill_identity(skill_id, display_name)
    event_timing = _text(timing, "trigger timing")
    if isinstance(priority, bool) or not isinstance(priority, int):
        msg = f"trigger {name}: priority must be an integer"
        raise ContentError(msg)
    capability = _Capability("trigger", stable_id, name, timing=event_timing, priority=priority)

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
    """Mark a method returning one ``ModifierSpec`` or an iterable of them.

    The method is evaluated once when the general is compiled. Its result is
    frozen into the content snapshot and is not a per-turn state hook.
    """

    stable_id, name = _skill_identity(skill_id, display_name)
    capability = _Capability("modifier", stable_id, name)

    def decorate(method: Callable[..., Any]) -> Callable[..., Any]:
        return _tag(method, capability)

    return decorate


def active_offers(
    skill_id: str | SkillId, display_name: str
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Mark the synchronous offer enumeration half of an active skill."""

    stable_id, name = _skill_identity(skill_id, display_name)
    capability = _Capability("active_offers", stable_id, name)

    def decorate(method: Callable[..., Any]) -> Callable[..., Any]:
        return _tag(method, capability)

    return decorate


def active_execute(
    skill_id: str | SkillId, display_name: str
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Mark the async execution half of an active skill."""

    stable_id, name = _skill_identity(skill_id, display_name)
    capability = _Capability("active_execute", stable_id, name)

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

        owner = cls()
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
            bound = getattr(owner, method_name)
            builder = builders.get(capability.skill_id)
            if builder is None:
                builder = _SkillBuilder(capability.display_name)
                builders[capability.skill_id] = builder
            elif builder.display_name != capability.display_name:
                msg = f"general {name}: skill {capability.skill_id} has conflicting display names"
                raise ContentError(msg)
            builder.parts.append((capability, bound, raw))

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


def _trigger_handler(
    bound: Callable[..., Any], raw: Callable[..., Any], skill: SkillId
) -> TriggerHandler:
    # New author methods annotate their first parameter as BoundPlayer and
    # receive the live role proxy. Existing methods keep their explicit
    # SkillContext parameter and compiled shell self during migration.
    parameters = list(inspect.signature(raw).parameters.values())
    bound_self = parameters[0].annotation in {"BoundPlayer", BoundPlayer}
    takes_context = len(parameters) == 3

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
        )
        typed = typed_window(event)
        payload = event if typed is None else typed
        if bound_self:
            actor = BoundPlayer(PlayerRef(player), ctx)
            if takes_context:
                await raw(actor, ctx, payload)
            else:
                await raw(actor, payload)
        else:
            await bound(ctx, payload)

    return handle


def _view_provider(bound: Callable[..., Any]) -> ViewAsProvider:
    def provider(
        view: ViewContext, player: PlayerId, instance: int, use: str
    ) -> Iterable[VirtualCard]:
        return bound(view, player, instance, use)

    return provider


def _active_offers(
    bound: Callable[..., Any],
) -> Callable[[Any, PlayerId, int], Iterable[ActiveOffer]]:
    def offers(runtime: Any, player: PlayerId, instance: int) -> Iterable[ActiveOffer]:
        return bound(RuleContext.wrap(runtime), player, instance)

    return offers


def _active_execute(
    bound: Callable[..., Any], raw: Callable[..., Any], skill: SkillId
) -> Callable[[Any, PlayerId, int, ActiveOffer], Awaitable[None]]:
    first = next(iter(inspect.signature(raw).parameters.values()))
    bound_self = first.annotation in {"BoundPlayer", BoundPlayer}

    async def execute(runtime: Any, player: PlayerId, instance: int, offer: ActiveOffer) -> None:
        async with runtime.invocation(skill=skill, owner=player, instance=instance) as scope:
            ctx = SkillContext(
                RuleContext.wrap(runtime),
                owner=player,
                skill=skill,
                instance=instance,
                invocation=scope.id,
            )
            if bound_self:
                await raw(BoundPlayer(PlayerRef(player), ctx), offer)
            else:
                await bound(ctx, offer)

    return execute


def _compile_skill(general_name: str, skill_id: SkillId, builder: _SkillBuilder) -> SkillDef:
    triggers: list[TriggerSpec] = []
    modifiers: list[ModifierSpec] = []
    view: ViewAsProvider | None = None
    offers: Callable[[Any, PlayerId, int], Iterable[ActiveOffer]] | None = None
    execute: Callable[[Any, PlayerId, int, ActiveOffer], Awaitable[None]] | None = None
    label = f"general {general_name}, skill {skill_id}"

    def fail(detail: str) -> ContentError:
        return ContentError(f"{label}: {detail}")

    for capability, bound, raw in builder.parts:
        part = capability.part
        if part == "trigger":
            if not inspect.iscoroutinefunction(bound):
                raise fail("a trigger handler must be async")
            triggers.append(
                TriggerSpec(
                    capability.timing, capability.priority, _trigger_handler(bound, raw, skill_id)
                )
            )
        elif part == "view_as":
            if inspect.iscoroutinefunction(bound):
                raise fail("a view-as provider must be synchronous")
            if view is not None:
                raise fail("only one view-as method is allowed per skill")
            view = _view_provider(bound)
        elif part == "modifier":
            try:
                produced = bound()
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
        elif part == "active_offers":
            if inspect.iscoroutinefunction(bound):
                raise fail("active offer enumeration must be synchronous")
            if offers is not None:
                raise fail("only one active offer method is allowed per skill")
            offers = _active_offers(bound)
        elif part == "active_execute":
            if not inspect.iscoroutinefunction(bound):
                raise fail("active execution must be async")
            if execute is not None:
                raise fail("only one active execution method is allowed per skill")
            execute = _active_execute(bound, raw, skill_id)
        else:
            raise fail(f"unknown capability {part!r}")

    if (offers is None) != (execute is None):
        raise fail("an active skill needs both an offers method and an execute method")
    active = ActiveSpec(offers, execute) if offers is not None and execute is not None else None
    if not triggers and not modifiers and view is None and active is None:
        raise fail("skill declares no behaviour")
    return SkillDef(
        id=skill_id,
        display_name=builder.display_name,
        triggers=tuple(triggers),
        modifiers=tuple(modifiers),
        view_as=view,
        active=active,
    )
