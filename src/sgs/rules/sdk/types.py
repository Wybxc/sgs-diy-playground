from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.engine.events import TriggerHandler
from sgs.engine.state import GameState
from sgs.rules.domain.patterns import EventPattern

ONCE_PER_TURN_COUNTER = "used_this_turn"


class CardZone(StrEnum):
    """Own card zones selectable by an active-skill parameter declaration."""

    HAND = "hand"
    EQUIPMENT = "equipment"


@dataclass(frozen=True, slots=True)
class SelectOwnCards:
    """Pre-commit parameter schema for selecting cards owned by the activator.

    The runtime asks this question before allocating a committed invocation.
    ``optional`` wraps the selection in an explicit none/some decision; choosing
    none is a decline, not an empty successful activation. This is an execution
    contract, not a frozen official rule text.
    """

    prompt: str
    zones: frozenset[CardZone]
    minimum: int = 1
    maximum: int | None = None
    optional: bool = False
    key: str = "select_cards"
    options_prompt: str = "请选择牌"

    def __post_init__(self) -> None:
        if not isinstance(self.prompt, str) or not self.prompt.strip():
            raise ValueError("SelectOwnCards needs a non-empty player prompt")
        if (
            not isinstance(self.zones, frozenset)
            or not self.zones
            or any(not isinstance(zone, CardZone) for zone in self.zones)
        ):
            raise ValueError("SelectOwnCards zones must be a non-empty frozenset of CardZone")
        if isinstance(self.minimum, bool) or not isinstance(self.minimum, int) or self.minimum < 1:
            raise ValueError("SelectOwnCards minimum must be a positive integer")
        if self.maximum is not None and (
            isinstance(self.maximum, bool)
            or not isinstance(self.maximum, int)
            or self.maximum < self.minimum
        ):
            raise ValueError("SelectOwnCards maximum must be None or an integer >= minimum")
        if not isinstance(self.optional, bool):
            raise ValueError("SelectOwnCards optional must be a bool")
        for value, label in ((self.key, "key"), (self.options_prompt, "options_prompt")):
            if not isinstance(value, str) or not value.strip() or "/" in value:
                raise ValueError(f"SelectOwnCards {label} must be a non-empty local key or label")


@dataclass(frozen=True, slots=True)
class SelectedCards:
    """Cards accepted before commit, with the zone each occupied at selection."""

    cards: tuple[CardId, ...]
    zones: tuple[CardZone, ...]

    def __post_init__(self) -> None:
        if len(self.cards) != len(self.zones) or len(set(self.cards)) != len(self.cards):
            raise ValueError("SelectedCards needs distinct cards paired with one origin zone each")


@dataclass(frozen=True, slots=True)
class OncePerTurn:
    """Declare at most one committed use per turn for a skill capability.

    Active skills check it before offering and charge it before ``committed``;
    triggers check it before allocating an opportunity and charge it only on an
    explicit commit. The runtime attaches a turn marker to each charge and
    clears every player's expired turn usages when ``set_phase_context`` starts
    a new turn id. A decline, rejected parameters, or ordinary confirm does not
    consume it; a committed handler keeps it even if its later effect fails.
    """


@dataclass(frozen=True)
class TriggerSpec:
    timing: str
    priority: int
    handler: TriggerHandler
    # Optional typed owner-relative qualification checked before opportunity.
    pattern: EventPattern[Any] | None = None
    # Optional per-grant turn counter checked before opportunity/charged on commit.
    counter: str | None = None


class ModifierOp(StrEnum):
    ADD = "add"
    SET = "set"
    PROHIBIT = "prohibit"


@dataclass(frozen=True)
class ModifierSpec:
    """One rule correction contributed by a skill instance.

    Lower layers are applied first. Inside a layer higher priority applies
    later. Ties are broken by seat and then skill instance, never by module or
    registration order.
    """

    key: str
    layer: int
    priority: int
    op: ModifierOp
    value: int
    reason: str = ""


@dataclass(frozen=True)
class VirtualCard:
    """A proposed logical card; the runtime attaches skill/instance attribution."""

    name: str
    materials: tuple[CardId, ...]
    use: str = "play"
    source_skill: SkillId | None = None
    source_instance: int | None = None


ViewAsProvider = Callable[[GameState, PlayerId, int, str], Iterable[VirtualCard]]


@dataclass(frozen=True)
class ActiveRequest:
    key: str
    label: str
    data: tuple[Any, ...] = ()


@dataclass(frozen=True)
class ActiveSpec:
    enumerate: Callable[[Any, PlayerId, int], Iterable[ActiveRequest]]
    execute: Callable[[Any, PlayerId, int, ActiveRequest], Awaitable[None]]


@dataclass(frozen=True)
class SkillDef:
    id: SkillId
    display_name: str
    triggers: tuple[TriggerSpec, ...] = ()
    modifiers: tuple[ModifierSpec, ...] = ()
    view_as: ViewAsProvider | None = None
    active: ActiveSpec | None = None


@dataclass(frozen=True)
class GeneralDef:
    """Versioned, data-only general definition.

    Behaviour lives in skills referenced by stable ``SkillId``. A general can
    therefore be validated against a content snapshot before any game starts.
    """

    id: str
    name: str
    faction: str
    max_health: int
    skills: tuple[SkillId, ...]


@dataclass(frozen=True)
class PackageRequirement:
    """Exact dependency pin: package name plus content digest."""

    name: str
    digest: str


@dataclass(frozen=True)
class ExtensionPackage:
    """Everything one trusted Python extension contributes to the rule layer.

    Packages are loaded by ``sgs.extensions.ExtensionLoader``; the runtime never
    imports extension modules itself. ``cards`` lists implemented card-name
    keys for coverage checks; physical card faces belong to a deck definition.
    """

    name: str
    version: str
    skills: tuple[SkillDef, ...] = ()
    generals: tuple[GeneralDef, ...] = ()
    cards: tuple[str, ...] = ()
    requires: tuple[PackageRequirement, ...] = ()

    @classmethod
    def from_generals(
        cls,
        *,
        name: str,
        version: str,
        generals: Iterable[object],
        cards: Iterable[str] = (),
        requires: Iterable[PackageRequirement] = (),
    ) -> ExtensionPackage:
        """Build a package from general classes, the only authoring unit.

        Each class contributes its data definition and every compiled skill.
        Plain ``SkillDef``/``GeneralDef`` arguments remain accepted by the
        dataclass for low-level tests and generated content, but extension
        authors normally provide classes only.
        """

        from .general import General

        definitions: list[GeneralDef] = []
        skills: list[SkillDef] = []
        for general_class in generals:
            if not isinstance(general_class, type) or not issubclass(general_class, General):
                msg = f"{general_class!r} is not a General subclass"
                raise TypeError(msg)
            compiled = general_class.compile()
            definitions.append(compiled.definition)
            skills.extend(compiled.skills)
        return cls(
            name=name,
            version=version,
            skills=tuple(skills),
            generals=tuple(definitions),
            cards=tuple(cards),
            requires=tuple(requires),
        )
