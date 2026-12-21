from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from sgs.contracts.ids import SkillId
from sgs.rules.domain.cardrules import CardRecastRule, CardUseRule

from .types import ExtensionPackage, GeneralDef, PackageRequirement, SkillDef


class ContentError(Exception):
    """An extension set is incomplete, inconsistent, or not version-pinned."""


def source_digest(path: Path) -> str:
    """Stable content digest of one Python file or a package's Python sources."""

    path = path.resolve()
    digest = hashlib.sha256()
    if path.is_dir():
        files = sorted(item for item in path.rglob("*.py") if "__pycache__" not in item.parts)
        if not files:
            msg = f"extension directory {path} contains no Python sources"
            raise ContentError(msg)
        for item in files:
            digest.update(item.relative_to(path).as_posix().encode("utf-8"))
            digest.update(b"\0")
            digest.update(item.read_bytes())
            digest.update(b"\0")
    elif path.is_file() and path.suffix == ".py":
        digest.update(path.read_bytes())
    else:
        msg = f"extension path {path} is neither a .py file nor a package directory"
        raise ContentError(msg)
    return digest.hexdigest()


@dataclass(frozen=True)
class PackagePin:
    """Identity of one loaded package in a rule snapshot."""

    name: str
    version: str
    digest: str

    @property
    def lock(self) -> str:
        return f"{self.name}=={self.version}#{self.digest}"


@dataclass(frozen=True)
class ContentBundle:
    """Immutable rule content snapshot used to build one RuleBook and its games."""

    packages: tuple[PackagePin, ...]
    skills: tuple[SkillDef, ...]
    generals: tuple[GeneralDef, ...]
    cards: tuple[str, ...]
    requirements: tuple[PackageRequirement, ...] = ()
    card_use_rules: tuple[CardUseRule, ...] = ()
    card_recast_rules: tuple[CardRecastRule, ...] = ()

    def skill(self, skill: SkillId) -> SkillDef:
        for definition in self.skills:
            if definition.id == skill:
                return definition
        msg = f"skill {skill} is not provided by the selected extensions"
        raise ContentError(msg)

    def general_by_id(self, general_id: str) -> GeneralDef:
        """Resolve one general strictly by its stable ``GeneralDef.id``."""

        if not isinstance(general_id, str) or not general_id.strip():
            raise ContentError("general id must be a non-empty string")
        for definition in self.generals:
            if definition.id == general_id:
                return definition
        msg = f"general id {general_id!r} is not provided by the selected extensions"
        raise ContentError(msg)

    def general(self, reference: str) -> GeneralDef:
        """Resolve a stable id or a display name that identifies one general."""

        if not isinstance(reference, str) or not reference.strip():
            raise ContentError("general reference must be a non-empty string")
        for definition in self.generals:
            if definition.id == reference:
                return definition
        matches = [definition for definition in self.generals if definition.name == reference]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            ids = ", ".join(sorted(definition.id for definition in matches))
            msg = (
                f"general display name {reference!r} is ambiguous among multiple "
                f"definitions; use a stable general id: {ids}"
            )
            raise ContentError(msg)
        msg = f"general {reference!r} is not provided by the selected extensions"
        raise ContentError(msg)

    @property
    def version(self) -> str:
        return ";".join(pin.lock for pin in self.packages)


class ContentRegistry:
    """Ordered installation and validation of extension packages."""

    def __init__(self) -> None:
        self._items: dict[str, tuple[ExtensionPackage, str]] = {}

    def install(self, package: ExtensionPackage, *, digest: str) -> PackagePin:
        if not package.name or not package.version:
            msg = "extension package needs a name and a version"
            raise ContentError(msg)
        if len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
            msg = "content digest must be a lowercase SHA-256 hex string"
            raise ContentError(msg)
        if package.name in self._items:
            old, old_digest = self._items[package.name]
            if old_digest == digest and old == package:
                return PackagePin(package.name, package.version, digest)
            msg = f"extension {package.name!r} is already installed with different content"
            raise ContentError(msg)
        self._check_internal_collisions(package)
        self._items[package.name] = (package, digest)
        return PackagePin(package.name, package.version, digest)

    @staticmethod
    def _check_internal_collisions(package: ExtensionPackage) -> None:
        skill_ids = [definition.id for definition in package.skills]
        if len(skill_ids) != len(set(skill_ids)):
            msg = f"{package.name}: duplicate skill id inside package"
            raise ContentError(msg)
        general_ids = [general.id for general in package.generals]
        if len(general_ids) != len(set(general_ids)):
            msg = f"{package.name}: duplicate general id inside package"
            raise ContentError(msg)
        for general in package.generals:
            registered = general.skills
            initial = general.initial_skills
            if len(initial) != len(set(initial)):
                msg = f"{package.name}: general {general.name} repeats an initial skill"
                raise ContentError(msg)
            undeclared = [skill for skill in initial if skill not in registered]
            if undeclared:
                msg = (
                    f"{package.name}: general {general.name} initially owns "
                    f"undeclared skills {undeclared}"
                )
                raise ContentError(msg)
            missing = [skill for skill in registered if skill not in skill_ids]
            if missing:
                msg = f"{package.name}: general {general.name} needs missing skills {missing}"
                raise ContentError(msg)
        if len(package.cards) != len(set(package.cards)):
            msg = f"{package.name}: duplicate card declaration"
            raise ContentError(msg)
        for label, rules, methods in (
            (
                "card-use",
                package.card_use_rules,
                ("accepts", "propose", "plan"),
            ),
            (
                "card-recast",
                package.card_recast_rules,
                ("accepts_recast", "propose_recasts", "plan_recast"),
            ),
        ):
            if not isinstance(rules, tuple) or len({id(rule) for rule in rules}) != len(rules):
                msg = f"{package.name}: {label} rules must be a tuple without duplicates"
                raise ContentError(msg)
            for rule in rules:
                if any(not callable(getattr(rule, method, None)) for method in methods):
                    msg = f"{package.name}: invalid {label} rule {rule!r}"
                    raise ContentError(msg)

    def resolve(self) -> ContentBundle:
        """Validate exact dependencies and cross-package uniqueness, then freeze."""

        pins: list[PackagePin] = []
        skills: list[SkillDef] = []
        generals: list[GeneralDef] = []
        cards: list[str] = []
        card_use_rules: list[CardUseRule] = []
        card_recast_rules: list[CardRecastRule] = []
        skill_owner: dict[SkillId, str] = {}
        general_ids: set[str] = set()
        for name, (package, digest) in sorted(self._items.items()):
            for requirement in package.requires:
                dependency = self._items.get(requirement.name)
                if dependency is None:
                    msg = f"{name}: missing extension requirement {requirement.name}"
                    raise ContentError(msg)
                if dependency[1] != requirement.digest:
                    msg = (
                        f"{name}: requires {requirement.name}#{requirement.digest}, "
                        f"installed digest is {dependency[1]}"
                    )
                    raise ContentError(msg)
            pins.append(PackagePin(name, package.version, digest))
            for definition in package.skills:
                if definition.id in skill_owner:
                    msg = (
                        f"skill {definition.id} is provided by both "
                        f"{skill_owner[definition.id]} and {name}"
                    )
                    raise ContentError(msg)
                skill_owner[definition.id] = name
                skills.append(definition)
            for general in package.generals:
                if general.id in general_ids:
                    msg = f"general id {general.id!r} is provided by multiple extensions"
                    raise ContentError(msg)
                general_ids.add(general.id)
                generals.append(general)
            cards.extend(f"{name}:{card}" for card in package.cards)
            card_use_rules.extend(package.card_use_rules)
            card_recast_rules.extend(package.card_recast_rules)

        return ContentBundle(
            packages=tuple(pins),
            skills=tuple(skills),
            generals=tuple(generals),
            cards=tuple(cards),
            requirements=tuple(
                req for _, (package, _) in sorted(self._items.items()) for req in package.requires
            ),
            card_use_rules=tuple(card_use_rules),
            card_recast_rules=tuple(card_recast_rules),
        )
