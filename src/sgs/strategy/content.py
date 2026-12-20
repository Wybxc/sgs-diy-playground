"""Versioned strategy content packages and independent strategy registry.

Extensions may export ``SGS_STRATEGY: StrategyPackage`` beside their rule
package. This module belongs to the strategy side only: the rule registry,
RuleBook, interpreter and runtime never import or consult it.
"""

from __future__ import annotations

import hashlib
import importlib.util
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

from sgs.contracts.choice import ChoiceView, Selection
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation

from .cognition import CognitionContribution, CognitionEngine
from .sdk.policy import Policy

STRATEGY_ENTRYPOINT_ATTRIBUTE = "SGS_STRATEGY"


class StrategyContentError(Exception):
    """A strategy package or bundle is malformed or inconsistently pinned."""


class StrategyLoadError(Exception):
    """A trusted strategy module could not be loaded or resolved."""


def strategy_source_digest(path: Path) -> str:
    """Stable SHA-256 digest of one strategy package source file/directory."""

    path = path.resolve()
    digest = hashlib.sha256()
    if path.is_dir():
        files = sorted(item for item in path.rglob("*.py") if "__pycache__" not in item.parts)
        if not files:
            raise StrategyContentError(f"strategy directory {path} contains no Python sources")
        for item in files:
            digest.update(item.relative_to(path).as_posix().encode("utf-8"))
            digest.update(b"\0")
            digest.update(item.read_bytes())
            digest.update(b"\0")
    elif path.is_file() and path.suffix == ".py":
        digest.update(path.read_bytes())
    else:
        raise StrategyContentError(
            f"strategy path {path} is neither a .py file nor a package directory"
        )
    return digest.hexdigest()


@dataclass(frozen=True, slots=True)
class StrategyPackagePin:
    name: str
    version: str
    digest: str

    @property
    def lock(self) -> str:
        return f"{self.name}=={self.version}#{self.digest}"


@dataclass(frozen=True, slots=True)
class RecommendedPolicy:
    """A default policy algorithm authored for one stable ``GeneralDef.id``.

    The experiment composition root supplies the same complete, already
    resolved public cognition environment to every policy that consumes it.
    A recommended strategy may replace the decision algorithm, but cannot
    silently narrow that shared environment; experiments ablate cognition in
    the resolved ``StrategyBundle`` instead.
    """

    general_id: str
    policy_id: str
    version: str
    factory: Callable[[], Policy]
    bundle_factory: Callable[[StrategyBundle, CognitionEngine], Policy] | None = None

    def __post_init__(self) -> None:
        for label, value in (
            ("general_id", self.general_id),
            ("policy_id", self.policy_id),
            ("version", self.version),
        ):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"recommended policy needs a non-empty {label}")
        if not callable(self.factory):
            raise ValueError("recommended policy factory must be callable")
        if self.bundle_factory is not None and not callable(self.bundle_factory):
            raise ValueError("recommended policy bundle factory must be callable")

    def create(
        self,
        bundle: StrategyBundle | None = None,
        *,
        cognition: CognitionEngine | None = None,
    ) -> Policy:
        if cognition is not None and not isinstance(cognition, CognitionEngine):
            raise TypeError("recommended policy cognition must be a CognitionEngine")
        if cognition is not None and bundle is None:
            raise ValueError("shared cognition injection requires its resolved strategy bundle")
        shared = None if bundle is None else bundle.cognition_engine()
        if (
            cognition is not None
            and shared is not None
            and cognition.contributions != shared.contributions
        ):
            msg = "shared cognition does not match the resolved strategy bundle"
            raise StrategyContentError(msg)
        if bundle is not None and self.bundle_factory is not None:
            assert shared is not None
            policy = self.bundle_factory(bundle, shared if cognition is None else cognition)
        else:
            policy = self.factory()
        if not callable(getattr(policy, "decide", None)):
            msg = f"recommended policy {self.policy_id} factory returned an invalid policy"
            raise TypeError(msg)
        policy_id = getattr(policy, "policy_id", None)
        if policy_id != self.policy_id:
            msg = f"recommended policy {self.policy_id!r} factory returned policy_id {policy_id!r}"
            raise StrategyContentError(msg)
        version = getattr(policy, "version", None)
        if not isinstance(version, str) or not (
            version == self.version or version.startswith(f"{self.version}+")
        ):
            msg = (
                f"recommended policy {self.policy_id!r} version {self.version!r} "
                f"does not match factory version {version!r}"
            )
            raise StrategyContentError(msg)
        policy_contributions = getattr(policy, "contributions", None)
        if (
            bundle is not None
            and self.bundle_factory is not None
            and policy_contributions is not None
        ):
            expected = shared.contributions if shared is not None else ()
            if tuple(policy_contributions) != expected:
                msg = (
                    f"recommended policy {self.policy_id!r} narrowed the resolved cognition "
                    "environment; replace or ablate contributions at the bundle level"
                )
                raise StrategyContentError(msg)
        return policy


@dataclass(frozen=True, slots=True)
class StrategyPackage:
    """Strategy-side companion to one extension package."""

    name: str
    version: str
    cognition: tuple[CognitionContribution, ...] = ()
    recommended_policies: tuple[RecommendedPolicy, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("strategy package needs a non-empty name")
        if not isinstance(self.version, str) or not self.version.strip():
            raise ValueError("strategy package needs a non-empty version")
        if not isinstance(self.cognition, tuple) or any(
            not isinstance(item, CognitionContribution) for item in self.cognition
        ):
            raise TypeError("strategy package cognition must be a tuple of contributions")
        if not isinstance(self.recommended_policies, tuple) or any(
            not isinstance(item, RecommendedPolicy) for item in self.recommended_policies
        ):
            raise TypeError("strategy package recommended_policies must be a tuple")


@dataclass(frozen=True, slots=True)
class StrategyBundle:
    """Resolved immutable strategy snapshot with independent content pins."""

    packages: tuple[StrategyPackagePin, ...] = ()
    contributions: tuple[CognitionContribution, ...] = ()
    recommendations: tuple[RecommendedPolicy, ...] = ()

    @property
    def version(self) -> str:
        return ";".join(pin.lock for pin in self.packages)

    @property
    def fingerprint(self) -> str:
        digest = hashlib.sha256()
        digest.update(self.version.encode("utf-8"))
        for contribution in sorted(self.contributions, key=lambda item: item.source):
            digest.update(b"\0cognition\0")
            if contribution.skill_id is not None:
                digest.update(str(contribution.skill_id).encode("utf-8"))
            else:
                digest.update(b"general:")
                digest.update(str(contribution.general_id).encode("utf-8"))
            digest.update(b"\0")
            digest.update(contribution.source.encode("utf-8"))
        for recommendation in sorted(self.recommendations, key=lambda item: item.general_id):
            digest.update(b"\0policy\0")
            digest.update(recommendation.general_id.encode("utf-8"))
            digest.update(b"\0")
            digest.update(f"{recommendation.policy_id}@{recommendation.version}".encode())
        return digest.hexdigest()

    def cognition_for(self, skill: SkillId | str) -> tuple[CognitionContribution, ...]:
        normalized = SkillId(skill)
        return tuple(
            sorted(
                (
                    item
                    for item in self.contributions
                    if item.skill_id is not None and item.skill == normalized
                ),
                key=lambda item: item.source,
            )
        )

    def cognition_for_general(self, general_id: str) -> tuple[CognitionContribution, ...]:
        """Return only contributions explicitly scoped to one stable general id."""

        return tuple(
            sorted(
                (
                    item
                    for item in self.contributions
                    if item.general_id is not None and item.general_id == general_id
                ),
                key=lambda item: item.source,
            )
        )

    def recommended_policy(self, general_id: str) -> RecommendedPolicy | None:
        return next(
            (item for item in self.recommendations if item.general_id == general_id),
            None,
        )

    def cognition_engine(self) -> CognitionEngine:
        """Build one immutable, deterministically indexed cognition environment."""

        return CognitionEngine(self.contributions)

    def without_cognition(self, *contribution_ids: str) -> StrategyBundle:
        """Return a bundle with named public contributions explicitly ablated.

        Packages and recommended policy algorithms stay intact. Only the
        cognitive environment changes, so experiment manifests can attribute a
        paired difference to knowledge removal rather than a policy swap.
        """

        requested = tuple(contribution_ids)
        if any(not isinstance(item, str) or not item.strip() for item in requested):
            raise ValueError("cognition ablation requires non-empty contribution ids")
        known = {item.contribution_id for item in self.contributions}
        unknown = tuple(item for item in requested if item not in known)
        if unknown:
            raise ValueError(f"unknown cognition contribution(s): {', '.join(unknown)}")
        removed = set(requested)
        return StrategyBundle(
            packages=self.packages,
            contributions=tuple(
                item for item in self.contributions if item.contribution_id not in removed
            ),
            recommendations=self.recommendations,
        )

    def manifest(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "fingerprint": self.fingerprint,
            "packages": [
                {"name": pin.name, "version": pin.version, "digest": pin.digest}
                for pin in self.packages
            ],
            "contributions": [
                (
                    {
                        "id": item.contribution_id,
                        "version": item.version,
                        "skill_id": str(item.skill_id),
                    }
                    if item.skill_id is not None
                    else {
                        "id": item.contribution_id,
                        "version": item.version,
                        "general_id": str(item.general_id),
                    }
                )
                for item in sorted(self.contributions, key=lambda value: value.source)
            ],
            "recommended_policies": [
                {
                    "general_id": item.general_id,
                    "policy_id": item.policy_id,
                    "version": item.version,
                }
                for item in sorted(self.recommendations, key=lambda value: value.general_id)
            ],
        }


class StrategyRegistry:
    """Install and freeze strategy packages without touching rule content."""

    def __init__(self) -> None:
        self._items: dict[str, tuple[StrategyPackage, str]] = {}

    def install(self, package: StrategyPackage, *, digest: str) -> StrategyPackagePin:
        if not isinstance(package, StrategyPackage):
            raise TypeError("strategy registry needs StrategyPackage values")
        if len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
            raise StrategyContentError("strategy digest must be a lowercase SHA-256 hex string")
        existing = self._items.get(package.name)
        if existing is not None:
            old, old_digest = existing
            if old_digest == digest and old == package:
                return StrategyPackagePin(package.name, package.version, digest)
            raise StrategyContentError(
                f"strategy package {package.name!r} is already installed with different content"
            )
        self._check_internal(package)
        self._items[package.name] = (package, digest)
        return StrategyPackagePin(package.name, package.version, digest)

    @staticmethod
    def _check_internal(package: StrategyPackage) -> None:
        ids = [item.contribution_id for item in package.cognition]
        if len(ids) != len(set(ids)):
            raise StrategyContentError(
                f"{package.name}: duplicate cognition contribution id inside package"
            )
        generals = [item.general_id for item in package.recommended_policies]
        if len(generals) != len(set(generals)):
            raise StrategyContentError(
                f"{package.name}: duplicate recommended policy target inside package"
            )

    def resolve(self) -> StrategyBundle:
        pins: list[StrategyPackagePin] = []
        contributions: list[CognitionContribution] = []
        recommendations: list[RecommendedPolicy] = []
        seen_contributions: set[str] = set()
        seen_recommendations: set[str] = set()
        for name, (package, digest) in sorted(self._items.items()):
            pins.append(StrategyPackagePin(name, package.version, digest))
            for contribution in package.cognition:
                if contribution.contribution_id in seen_contributions:
                    raise StrategyContentError(
                        f"duplicate cognition contribution {contribution.contribution_id!r} "
                        "across strategy packages"
                    )
                seen_contributions.add(contribution.contribution_id)
                contributions.append(contribution)
            for recommendation in package.recommended_policies:
                if recommendation.general_id in seen_recommendations:
                    raise StrategyContentError(
                        f"duplicate recommended policy for {recommendation.general_id!r}"
                    )
                seen_recommendations.add(recommendation.general_id)
                recommendations.append(recommendation)
        return StrategyBundle(
            packages=tuple(pins),
            contributions=tuple(contributions),
            recommendations=tuple(recommendations),
        )


class StrategyLoader:
    """Load trusted Python strategy modules exporting ``SGS_STRATEGY``."""

    def __init__(self, registry: StrategyRegistry | None = None) -> None:
        self.registry = StrategyRegistry() if registry is None else registry
        self.loaded: list[tuple[StrategyPackage, StrategyPackagePin, Path]] = []

    def load_source(self, source: str | Path) -> StrategyPackagePin:
        path = Path(source).resolve()
        if path.is_dir():
            location = path / "__init__.py"
            if not location.is_file():
                raise StrategyLoadError(f"strategy package {path} has no __init__.py")
            search_locations: list[str] | None = [str(path)]
        else:
            location = path
            search_locations = None
        try:
            digest = strategy_source_digest(path)
        except OSError as error:
            raise StrategyLoadError(f"cannot read strategy source {path}: {error}") from error
        module_name = f"_sgs_strategy_{digest[:24]}"
        existing = sys.modules.get(module_name)
        if existing is not None:
            module = existing
        else:
            spec = importlib.util.spec_from_file_location(
                module_name,
                location,
                submodule_search_locations=search_locations,
            )
            if spec is None or spec.loader is None:
                raise StrategyLoadError(f"cannot create an import spec for {path}")
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            try:
                spec.loader.exec_module(module)
            except Exception as error:
                sys.modules.pop(module_name, None)
                raise StrategyLoadError(
                    f"importing strategy module {path} failed: {error}"
                ) from error
        package = self._entrypoint(module, path)
        try:
            pin = self.registry.install(package, digest=digest)
        except StrategyContentError as error:
            if existing is None:
                sys.modules.pop(module_name, None)
            raise StrategyLoadError(str(error)) from error
        self.loaded.append((package, pin, path))
        return pin

    def load_paths(self, sources: Sequence[str | Path]) -> StrategyBundle:
        for source in sources:
            self.load_source(source)
        try:
            return self.registry.resolve()
        except StrategyContentError as error:
            raise StrategyLoadError(str(error)) from error

    @staticmethod
    def _entrypoint(module: ModuleType, path: Path) -> StrategyPackage:
        package = getattr(module, STRATEGY_ENTRYPOINT_ATTRIBUTE, None)
        if not isinstance(package, StrategyPackage):
            raise StrategyLoadError(
                f"{path} must export {STRATEGY_ENTRYPOINT_ATTRIBUTE}: StrategyPackage"
            )
        return package


def seat_policy_factory(
    bundle: StrategyBundle,
    *,
    general_ids_by_seat: Mapping[PlayerId, str],
    fallback: Callable[[str, PlayerId, int], Policy],
    use_recommendations: bool = True,
) -> Callable[[str, PlayerId, int], Policy]:
    """Create a fresh policy per seat, preferring the stable general-id recommendation."""

    shared_cognition = bundle.cognition_engine()

    def factory(game_id: str, player: PlayerId, seed: int) -> Policy:
        general_id = general_ids_by_seat.get(player)
        recommendation = (
            bundle.recommended_policy(general_id)
            if use_recommendations and general_id is not None
            else None
        )
        if recommendation is not None:
            policy = recommendation.create(bundle, cognition=shared_cognition)
            return _BoundRecommendedPolicy(
                policy,
                bundle_fingerprint=bundle.fingerprint,
            )
        return fallback(game_id, player, seed)

    return factory


@dataclass(slots=True)
class _BoundRecommendedPolicy:
    """Attach the strategy package fingerprint to a recommended policy identity."""

    _policy: Policy
    bundle_fingerprint: str

    @property
    def policy_id(self) -> str:
        return self._policy.policy_id

    @property
    def version(self) -> str:
        return f"{self._policy.version}+bundle:{self.bundle_fingerprint[:12]}"

    async def decide(
        self,
        observation: Observation,
        request: DecisionRequest,
        choice: ChoiceView,
    ) -> Selection:
        return await self._policy.decide(observation, request, choice)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._policy, name)


__all__ = [
    "STRATEGY_ENTRYPOINT_ATTRIBUTE",
    "RecommendedPolicy",
    "StrategyBundle",
    "StrategyContentError",
    "StrategyLoadError",
    "StrategyLoader",
    "StrategyPackage",
    "StrategyPackagePin",
    "StrategyRegistry",
    "seat_policy_factory",
    "strategy_source_digest",
]
