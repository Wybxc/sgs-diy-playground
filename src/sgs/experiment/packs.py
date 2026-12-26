"""Trusted local discovery of versioned general pools over the existing SDK.

A pack names the definitions it makes selectable. Dependencies supply definitions
but do not automatically add candidates. Only a caller's explicit local catalog
may supply import paths. A trace or an analysis archive never supplies code.
"""

from __future__ import annotations

import json
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any

from sgs.experiment.rule_evidence import digest
from sgs.rules.sdk.content import ContentBundle
from sgs.rules.sdk.loader import ExtensionLoader
from sgs.strategy.content import StrategyBundle, StrategyLoader

CATALOG_SCHEMA = "sgs.pack-catalog/1"


def _unique_object(entries: list[tuple[str, Any]]) -> dict[str, Any]:
    table: dict[str, Any] = {}
    for key, value in entries:
        if key in table:
            raise ValueError(f"duplicate JSON key {key!r}")
        table[key] = value
    return table


def read_table(path: Path) -> dict[str, Any]:
    """Both author TOML and canonical JSON reject duplicate keys."""
    text = path.read_text(encoding="utf-8")
    value = (
        tomllib.loads(text)
        if path.suffix == ".toml"
        else json.loads(text, object_pairs_hook=_unique_object)
    )
    return table(value, str(path))


def table(value: Any, label: str, allowed: set[str] | None = None) -> dict[str, Any]:
    if not isinstance(value, dict) or not all(isinstance(k, str) for k in value):
        raise ValueError(f"{label}: expected a table")
    if allowed is not None and (unknown := set(value) - allowed):
        raise ValueError(f"{label}: unknown fields {sorted(unknown)}")
    return value


def identifier(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value or value.strip() != value:
        raise ValueError(f"{label}: expected a non-empty identifier without surrounding space")
    return value


def names(values: Any, label: str, *, required: bool = False) -> tuple[str, ...]:
    if not isinstance(values, (tuple, list)) or (required and not values):
        raise ValueError(f"{label}: expected {'a non-empty' if required else 'a'} list")
    return tuple(sorted({identifier(value, label) for value in values}))


@dataclass(frozen=True, slots=True)
class GeneralPack:
    """A versioned selection of existing content, not another skill registry."""

    name: str
    version: str
    sources: tuple[str, ...]
    members: tuple[str, ...] | None
    requires: tuple[str, ...]
    conflicts: tuple[str, ...]

    @classmethod
    def parse(cls, name: str, row: Any) -> GeneralPack:
        label = f"packs.{identifier(name, 'pack name')}"
        data = table(row, label, {"version", "sources", "members", "requires", "conflicts"})
        result = cls(
            name=name,
            version=identifier(data.get("version"), label + ".version"),
            sources=names(data.get("sources"), label + ".sources", required=True),
            members=names(data["members"], label + ".members") if "members" in data else None,
            requires=names(data.get("requires", []), label + ".requires"),
            conflicts=names(data.get("conflicts", []), label + ".conflicts"),
        )
        if name in result.conflicts:
            raise ValueError(f"{label}: pack conflicts with itself")
        return result


@dataclass(frozen=True, slots=True)
class ResolvedPacks:
    content: ContentBundle
    strategy: StrategyBundle
    eligible: tuple[str, ...]
    _manifest: str

    def manifest(self) -> dict[str, Any]:
        """A portable copy. No filenames, modules, handlers or Python objects."""
        return json.loads(self._manifest)


@dataclass(frozen=True, slots=True)
class PackCatalog:
    extensions: Mapping[str, Path]
    strategies: Mapping[str, Path]
    packs: Mapping[str, GeneralPack]

    @classmethod
    def read(cls, path: Path) -> PackCatalog:
        data = table(read_table(path), "catalog", {"schema", "extensions", "strategies", "packs"})
        if data.get("schema") != CATALOG_SCHEMA:
            raise ValueError("unsupported pack catalog schema")

        def sources(field: str) -> Mapping[str, Path]:
            return MappingProxyType(
                {
                    identifier(alias, field): path.parent / identifier(source, f"{field}.{alias}")
                    for alias, source in table(data.get(field, {}), field).items()
                }
            )

        packs = {
            alias: GeneralPack.parse(alias, row)
            for alias, row in table(data.get("packs"), "packs").items()
        }
        extensions = sources("extensions")
        for pack in packs.values():
            missing = set(pack.sources) - extensions.keys()
            absent = set((*pack.requires, *pack.conflicts)) - packs.keys()
            if missing or absent:
                raise ValueError(
                    f"{pack.name}: unknown sources {sorted(missing)} or packs {sorted(absent)}"
                )
        return cls(extensions, sources("strategies"), MappingProxyType(packs))

    def _active(self, selected: tuple[str, ...]) -> tuple[GeneralPack, ...]:
        active: dict[str, GeneralPack] = {}

        def visit(name: str, stack: tuple[str, ...]) -> None:
            if name in stack:
                raise ValueError("circular pack dependency: " + " -> ".join((*stack, name)))
            if name in active:
                return
            if name not in self.packs:
                raise ValueError(f"unknown general pack {name!r}")
            pack = self.packs[name]
            for dependency in pack.requires:
                visit(dependency, (*stack, name))
            active[name] = pack

        for alias in selected:
            visit(alias, ())
        for pack in active.values():
            if conflicts := active.keys() & set(pack.conflicts):
                raise ValueError(f"{pack.name}: conflicts with {sorted(conflicts)}")
        return tuple(active[name] for name in sorted(active))

    def resolve(self, packs: Sequence[str], strategies: Sequence[str] = ()) -> ResolvedPacks:
        """Resolve each active source once, reusing both typed package registries."""
        selected = names(packs, "packs", required=True)
        active = self._active(selected)
        ai = names(strategies, "strategies")
        if unknown := set(ai) - self.strategies.keys():
            raise ValueError(f"unknown strategies {sorted(unknown)}")
        loader = ExtensionLoader()
        loaded = {
            key: loader.load_source(self.extensions[key])
            for key in sorted({ref for pack in active for ref in pack.sources})
        }
        content = loader.registry.resolve()
        members: set[str] = set()
        entries = []
        for pack in active:
            provided = {g.id for key in pack.sources for g in loaded[key].package.generals}
            ids = provided if pack.members is None else set(pack.members)
            if unknown := ids - provided:
                raise ValueError(f"{pack.name}: members outside its sources: {sorted(unknown)}")
            if pack.name in selected:
                members.update(ids)
            descriptor = {
                "name": pack.name,
                "version": pack.version,
                "requires": list(pack.requires),
                "conflicts": list(pack.conflicts),
                "sources": sorted({loaded[key].pin.lock for key in pack.sources}),
                "members": sorted(ids),
            }
            entries.append({**descriptor, "digest": digest(descriptor)})
        if not members:
            raise ValueError("selected packs contain no selectable generals")

        strategies_loader = StrategyLoader()
        pins = {key: strategies_loader.load_source(self.strategies[key]).lock for key in ai}
        strategy = strategies_loader.registry.resolve()
        for rec in strategy.recommendations:
            content.general_by_id(rec.general_id)
        for item in strategy.contributions:
            if item.general_id is not None:
                content.general_by_id(item.general_id)
            else:
                content.skill(item.skill)
        eligible = tuple(sorted(members))
        manifest = {
            "schema": CATALOG_SCHEMA,
            "selected": list(selected),
            "packs": entries,
            "eligible": list(eligible),
            "extensions": [asdict(pin) for pin in content.packages],
            "requirements": [asdict(req) for req in content.requirements],
            "strategy_sources": pins,
            "strategy": strategy.manifest(),
        }
        return ResolvedPacks(content, strategy, eligible, json.dumps(manifest, ensure_ascii=False))
