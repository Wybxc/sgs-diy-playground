from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.engine.events import TriggerHandler
from sgs.rules.domain.view import ViewContext


@dataclass(frozen=True)
class TriggerSpec:
    timing: str
    priority: int
    handler: TriggerHandler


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
    """A logical card assembled from physical materials in the owner's hand."""

    name: str
    materials: tuple[CardId, ...]
    source_skill: SkillId
    source_instance: int
    use: str = "play"


ViewAsProvider = Callable[[ViewContext, PlayerId, int, str], Iterable[VirtualCard]]


@dataclass(frozen=True)
class ActiveOffer:
    key: str
    label: str
    data: tuple[Any, ...] = ()


@dataclass(frozen=True)
class ActiveSpec:
    enumerate: Callable[[Any, PlayerId, int], Iterable[ActiveOffer]]
    execute: Callable[[Any, PlayerId, int, ActiveOffer], Awaitable[None]]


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
