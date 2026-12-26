"""Portable development-environment locks. Only a local catalog supplies code."""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
from random import Random
from typing import Any, cast

from sgs.contracts.ids import PlayerId
from sgs.contracts.trace import TraceDocument
from sgs.experiment.allocation import ALLOCATION_SCHEMA, Arrangement, SelectionPlan, integer
from sgs.experiment.packs import PackCatalog, ResolvedPacks, identifier, names, table
from sgs.experiment.rule_evidence import digest
from sgs.rules.sdk import ContentBundle
from sgs.rules.standard_military import BASELINE
from sgs.simulation.production import (
    DEFAULT_MAX_EFFECTS,
    DevelopmentConfig,
    DevelopmentRun,
    _run_identity_game,
    validate_draft_content,
)
from sgs.simulation.provenance import implementation_provenance
from sgs.strategy.content import StrategyBundle, seat_policy_factory
from sgs.strategy.policies.belief import BeliefStructuredPolicy
from sgs.strategy.policies.cognitive import CognitiveStructuredPolicy
from sgs.strategy.policies.draft import DraftBeliefPolicy, DraftMode
from sgs.strategy.policies.structured import StructuredDevelopmentPolicy
from sgs.strategy.policies.uniform import UniformPolicy
from sgs.strategy.sdk.policy import Policy
from sgs.trace.replay import ReplayMismatch

PLAN_SCHEMA = "sgs.identity-environment/1"
LOCK_SCHEMA = "sgs.environment-lock/1"
SCOPE = "development-not-admitted"
TARGET = {
    "ruleset": "standard-military",
    "baseline": BASELINE,
    "mode": "identity8",
    "deck": "target",
}


@dataclass(frozen=True, slots=True)
class Algorithm:
    kind: str
    identity_weight: int

    @classmethod
    def parse(cls, raw: Any, label: str) -> Algorithm:
        data = table(raw, label, {"kind", "identity_weight"})
        kind = identifier(data.get("kind", "belief"), label + ".kind")
        if kind not in {"belief", "cognitive", "structured", "uniform", "recommended"}:
            raise ValueError(f"{label}: unknown policy {kind!r}")
        weight = integer(data.get("identity_weight", 18), label + ".identity_weight")
        if weight < 0 or ("identity_weight" in data and kind != "belief"):
            raise ValueError("only belief accepts an explicit non-negative identity_weight")
        return cls(kind, weight)

    def manifest(self) -> dict[str, Any]:
        if self.kind == "belief":
            return {"kind": self.kind, "identity_weight": self.identity_weight}
        return {"kind": self.kind}


@dataclass(frozen=True, slots=True)
class PolicyPlan:
    field: Algorithm
    focus: Algorithm | None
    packages: tuple[str, ...]
    ablate: tuple[str, ...]
    draft: DraftMode | None

    @classmethod
    def parse(cls, raw: Any, selection: SelectionPlan) -> PolicyPlan:
        data = table(raw, "policy", {"field", "focus", "packages", "ablate", "draft"})
        field = Algorithm.parse(data.get("field", {}), "policy.field")
        focus = None
        if "focus" in data:
            if not selection.focus:
                raise ValueError("focus policy requires a fixed candidate")
            focus = Algorithm.parse(data["focus"], "policy.focus")
        draft = None
        if selection.method == "draft":
            value = data.get("draft", "uniform")
            if field.kind != "belief" or value not in ("first", "uniform"):
                raise ValueError("private selection requires belief with first or uniform draft")
            draft = cast(DraftMode, value)
        elif "draft" in data:
            raise ValueError("draft policy requires private selection")
        packages = names(data.get("packages", []), "policy.packages")
        if any(opt and opt.kind == "recommended" for opt in (focus, field)) and not packages:
            raise ValueError("recommended policy requires strategy packages")
        return cls(field, focus, packages, names(data.get("ablate", []), "policy.ablate"), draft)

    def manifest(self) -> dict[str, Any]:
        return {
            "packages": list(self.packages),
            "ablate": list(self.ablate),
            "field": self.field.manifest(),
            **({"focus": self.focus.manifest()} if self.focus is not None else {}),
            **({"draft": self.draft} if self.draft is not None else {}),
        }

    def create(
        self,
        bundle: StrategyBundle,
        arrangement: Arrangement,
        player: PlayerId,
        stream: int,
    ) -> Policy:
        """Only the composition root sees allocation labels and seed inputs."""
        option = self.focus if self.focus and player == arrangement.focus_seat else self.field
        if self.draft is not None:
            key = digest([PLAN_SCHEMA, "draft", stream, arrangement.seed, int(player)])
            return DraftBeliefPolicy(
                self.draft,
                draft_rng=Random(key),
                bundle=bundle,
                identity_weight=option.identity_weight,
            )
        if option.kind == "recommended":
            assert arrangement.generals is not None
            factory = seat_policy_factory(
                bundle,
                general_ids_by_seat={player: arrangement.generals[player - 1]},
                fallback=lambda *_: BeliefStructuredPolicy(bundle),
            )
            return factory("", player, arrangement.seed)
        if option.kind == "uniform":
            key = digest([PLAN_SCHEMA, "policy", stream, arrangement.seed, int(player)])
            return UniformPolicy(int(key, 16))
        if option.kind == "structured":
            return StructuredDevelopmentPolicy()
        if option.kind == "cognitive":
            return CognitiveStructuredPolicy(bundle)
        return BeliefStructuredPolicy(bundle, identity_weight=option.identity_weight)


@dataclass(frozen=True, slots=True)
class EnvironmentPlan:
    name: str
    version: str
    seeds: tuple[int, ...]
    packs: tuple[str, ...]
    selection: SelectionPlan
    policy: PolicyPlan
    max_phases: int
    max_actions: int
    max_effects: int

    @classmethod
    def parse(cls, raw: Any, eligible: tuple[str, ...]) -> EnvironmentPlan:
        data = table(
            raw,
            "environment",
            {
                "schema",
                "name",
                "version",
                "seeds",
                "packs",
                "target",
                "selection",
                "policy",
                "budget",
            },
        )
        if data.get("schema") != PLAN_SCHEMA:
            raise ValueError("unsupported environment schema")
        if data.get("target", TARGET) != TARGET:
            raise ValueError(f"unavailable mode, rule version or deck; supported target: {TARGET}")
        seeds = data.get("seeds")
        if not isinstance(seeds, list) or not seeds:
            raise ValueError("seeds must be a non-empty array")
        seeds = tuple(integer(seed, "seed") for seed in seeds)
        if len(seeds) != len(set(seeds)):
            raise ValueError("duplicate seed in environment")
        selection = SelectionPlan.parse(data.get("selection", {}), eligible)
        policy = PolicyPlan.parse(data.get("policy", {}), selection)
        budget = table(data.get("budget", {}), "budget", {"phases", "actions", "effects"})
        return cls(
            identifier(data.get("name"), "environment name"),
            identifier(data.get("version"), "environment version"),
            seeds,
            names(data.get("packs"), "packs", required=True),
            selection,
            policy,
            integer(budget.get("phases", 384), "phases", positive=True),
            integer(budget.get("actions", 1000), "actions", positive=True),
            integer(budget.get("effects", DEFAULT_MAX_EFFECTS), "effects", positive=True),
        )

    @property
    def design(self) -> str:
        if self.selection.method == "draft" and self.selection.roles == "dealt":
            return "natural-private-draft"
        return "controlled-allocation"

    def manifest(self) -> dict[str, Any]:
        return {
            "schema": PLAN_SCHEMA,
            "name": self.name,
            "version": self.version,
            "target": dict(TARGET),
            "seeds": list(self.seeds),
            "packs": list(self.packs),
            "selection": self.selection.manifest(),
            "policy": self.policy.manifest(),
            "budget": {
                "phases": self.max_phases,
                "actions": self.max_actions,
                "effects": self.max_effects,
            },
        }


def _composition_digest() -> str:
    root = Path(__file__).resolve().parents[1]
    files = (
        "experiment/packs.py",
        "experiment/allocation.py",
        "experiment/environment.py",
        "simulation/production.py",
        "simulation/experiment_design.py",
    )
    return digest({key: sha256((root / key).read_bytes()).hexdigest() for key in files})


def _draft_content(packs: ResolvedPacks, plan: SelectionPlan) -> ContentBundle:
    if plan.method != "draft":
        return packs.content
    # Retain all skill definitions (including dependencies of dynamic grants).
    # Only the general pool used by the production dealer changes.
    content = replace(
        packs.content,
        generals=tuple(packs.content.general_by_id(key) for key in plan.draft_pool),
    )
    validate_draft_content(content)
    return content


@dataclass(frozen=True, slots=True)
class Environment:
    plan: EnvironmentPlan
    content: ContentBundle
    strategy: StrategyBundle
    fingerprint: str
    _manifest: str

    @classmethod
    def resolve(cls, catalog: PackCatalog, settings: dict[str, Any]) -> Environment:
        chosen = names(settings.get("packs"), "packs", required=True)
        policy = table(settings.get("policy", {}), "policy")
        strategies = names(policy.get("packages", []), "policy.packages")
        resolved = catalog.resolve(chosen, strategies)
        plan = EnvironmentPlan.parse(settings, resolved.eligible)
        strategy = resolved.strategy.without_cognition(*plan.policy.ablate)
        if (
            plan.policy.field.kind == "recommended"
            or (plan.policy.focus and plan.policy.focus.kind == "recommended")
        ) and not strategy.recommendations:
            raise ValueError("no recommended policy supplied")
        content = _draft_content(resolved, plan.selection)
        manifest = {
            "scope": SCOPE,
            "design": plan.design,
            "allocation_schema": ALLOCATION_SCHEMA,
            "settings": plan.manifest(),
            "catalog": resolved.manifest(),
            "active_strategy": strategy.manifest(),
            "provenance": implementation_provenance(),
            "composition_digest": _composition_digest(),
        }
        return cls(
            plan, content, strategy, digest(manifest), json.dumps(manifest, ensure_ascii=False)
        )

    @classmethod
    def from_lock(cls, catalog: PackCatalog, lock: dict[str, Any]) -> Environment:
        manifest = check_lock(lock)
        result = cls.resolve(catalog, manifest["settings"])
        if result.fingerprint != lock["digest"]:
            raise ValueError(
                "environment drift: catalog, settings, policy or implementation changed"
            )
        return result

    def lock(self) -> dict[str, Any]:
        return {
            "schema": LOCK_SCHEMA,
            "manifest": json.loads(self._manifest),
            "digest": self.fingerprint,
        }

    def allocation(self, seed: int) -> Arrangement:
        if integer(seed, "seed") not in self.plan.seeds:
            raise ValueError(f"seed {seed} outside locked plan")
        return self.plan.selection.arrange(seed, self.plan.seeds.index(seed))

    def play(
        self, seed: int, *, replay: TraceDocument | None = None
    ) -> tuple[DevelopmentRun, dict[PlayerId, Policy]]:
        arrangement = self.allocation(seed)
        config = DevelopmentConfig(
            seed=seed,
            game_id=game_identifier(self.fingerprint, seed),
            max_phases=self.plan.max_phases,
            max_actions=self.plan.max_actions,
            max_effects=self.plan.max_effects,
            roles=arrangement.role_map(),
            policy="belief"
            if self.plan.policy.field.kind in {"belief", "recommended"}
            else "uniform"
            if self.plan.policy.field.kind == "uniform"
            else "structured",
            generals=arrangement.generals,
            select_generals=self.plan.selection.method == "draft",
        )
        players: dict[PlayerId, Policy] = {}

        def factory(_game: str, player: PlayerId, _seed: int) -> Policy:
            agent = self.plan.policy.create(
                self.strategy, arrangement, player, self.plan.selection.stream
            )
            players[player] = agent
            return agent

        result = _run_identity_game(
            config,
            factory,
            content=self.content,
            replay=replay,
            reference=None,
            environment={"lock": self.lock(), "allocation": arrangement.manifest()},
        )
        return result, players

    def replay(self, document: TraceDocument) -> TraceDocument:
        recorded = document.scenario.get("environment")
        if not isinstance(recorded, dict) or digest(recorded.get("lock")) != digest(self.lock()):
            raise ReplayMismatch("recorded environment does not match the supplied lock")
        if digest(recorded.get("allocation")) != digest(self.allocation(document.seed).manifest()):
            raise ReplayMismatch("recorded scenario allocation does not match the locked seed")
        return self.play(document.seed, replay=document)[0].trace


def game_identifier(fingerprint: str, seed: int) -> str:
    return f"environment-{fingerprint[:16]}-{seed}"


def check_lock(value: Any) -> dict[str, Any]:
    """Read-only lock integrity. No local source files or imports are needed."""
    data = table(value, "lock", {"schema", "manifest", "digest"})
    manifest = table(data.get("manifest"), "manifest")
    if (
        data.get("schema") != LOCK_SCHEMA
        or data.get("digest") != digest(manifest)
        or manifest.get("scope") != SCOPE
        or manifest.get("allocation_schema") != ALLOCATION_SCHEMA
    ):
        raise ValueError("invalid environment lock or digest")
    table(manifest.get("settings"), "settings")
    return manifest
