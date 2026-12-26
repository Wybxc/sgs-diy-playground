"""Production-rule development runs and deterministic from-start replay.

This is a composition root: it builds the target deck, identity setup,
strategy instances, production turn loop, and trace document. It does not
implement card settlement and its capped/unresolved runs are never admitted
formal experiments.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Literal, cast

from sgs.contracts.ids import PlayerId
from sgs.contracts.trace import SCHEMA_VERSION, TraceDocument
from sgs.effects import Completed, StepBudgetExceeded, Terminated
from sgs.engine.errors import DecisionRejectedError
from sgs.engine.randomness import SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import Card, GameState, PlayerState, SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import RuleViolation
from sgs.rules.domain.interpreter import run_rule_program
from sgs.rules.identity import Role, Victory
from sgs.rules.outcome import GameDraw
from sgs.rules.sdk import ContentBundle, ContentRegistry, GeneralDef, RuleBook
from sgs.rules.standard_military import BASELINE, build_target_deck
from sgs.rules.standard_military.identity import _general_selection_pool, setup_identity_game
from sgs.rules.standard_military.loop import GameLoopResult, run_game
from sgs.rules.standard_military.observation import build_production_observation
from sgs.rules.standard_military.play import ModifierConflict, install_standard_military_session
from sgs.rules.standard_military.session_state import standard_military_state
from sgs.strategy.policies.belief import BeliefStructuredPolicy
from sgs.strategy.policies.structured import StructuredDevelopmentPolicy
from sgs.strategy.policies.uniform import UniformPolicy
from sgs.strategy.sdk.oracle import PolicyDecisionOracle
from sgs.strategy.sdk.policy import Policy
from sgs.trace.recorder import MemoryRecorder
from sgs.trace.replay import Playback, PlaybackChanceOracle, ReplayMismatch

from .provenance import card_catalog, implementation_provenance

type RunStatus = Literal[
    "development-terminal",
    "reference-terminal",
    "capped",
    "invalid-policy",
    "rule-violation",
    "simulation-error",
]
type PolicyFactory = Callable[[str, PlayerId, int], Policy]
type BuiltinPolicy = Literal["uniform", "structured", "belief"]
DEFAULT_MAX_EFFECTS = 50_000


@dataclass(frozen=True, slots=True)
class DevelopmentConfig:
    """Reproducible eight-seat standard identity setup and bounded run."""

    seed: int = 7
    game_id: str = "standard-military-development"
    max_phases: int = 200
    max_actions: int = 500
    max_effects: int = DEFAULT_MAX_EFFECTS
    roles: Mapping[PlayerId, Role] | None = None
    policy: BuiltinPolicy = "uniform"
    generals: tuple[str, ...] | None = None
    select_generals: bool = False

    def __post_init__(self) -> None:
        for label, value in (
            ("seed", self.seed),
            ("max_phases", self.max_phases),
            ("max_actions", self.max_actions),
            ("max_effects", self.max_effects),
        ):
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError(f"{label} must be an integer")
        if self.max_phases <= 0 or self.max_actions <= 0 or self.max_effects <= 0:
            raise ValueError("phase, action and effect budgets must be positive")
        if not isinstance(self.game_id, str) or not self.game_id.strip():
            raise ValueError("game_id must be a non-empty string")
        if type(self.select_generals) is not bool:
            raise ValueError("select_generals must be a bool")
        if self.select_generals and self.generals is not None:
            raise ValueError("private draft and fixed general assignments are mutually exclusive")
        if self.policy not in {"uniform", "structured", "belief"}:
            raise ValueError("policy must be 'uniform', 'structured' or 'belief'")
        if self.generals is not None:
            if not isinstance(self.generals, tuple) or len(self.generals) != 8:
                raise ValueError("generals must be null or a tuple of eight general references")
            if any(not isinstance(ref, str) or not ref.strip() for ref in self.generals):
                raise ValueError("every assigned general reference must be a non-empty string")

    def scenario(self) -> dict[str, Any]:
        return {
            "mode": "development-not-admitted",
            "ruleset": "standard-military",
            "candidate_baseline": BASELINE,
            **({"select_generals": True} if self.select_generals else {}),
            "seats": 8,
            "max_phases": self.max_phases,
            "max_actions": self.max_actions,
            "max_effects": self.max_effects,
            "policy": self.policy,
            "generals": None if self.generals is None else list(self.generals),
            "general_ids": None,
            "roles": None
            if self.roles is None
            else {
                str(int(player)): role.value
                for player, role in sorted(self.roles.items(), key=lambda item: int(item[0]))
            },
        }

    @classmethod
    def from_document(cls, document: TraceDocument) -> DevelopmentConfig:
        """Rebuild the recorded development config for deterministic replay."""

        scenario = document.scenario
        if "environment" in scenario:
            raise ReplayMismatch("a pinned development environment requires sgs-env replay")
        if (
            scenario.get("mode") != "development-not-admitted"
            or scenario.get("ruleset") != "standard-military"
            or scenario.get("seats") != 8
        ):
            raise ReplayMismatch("trace does not contain a development simulation scenario")
        try:
            raw_roles = scenario.get("roles")
            roles: dict[PlayerId, Role] | None
            if raw_roles is None:
                roles = None
            elif isinstance(raw_roles, dict):
                roles = {}
                for raw_player, raw_role in raw_roles.items():
                    if (
                        not isinstance(raw_player, str)
                        or not raw_player.isdecimal()
                        or not isinstance(raw_role, str)
                    ):
                        raise ValueError("roles must map numeric seat strings to role names")
                    roles[PlayerId(int(raw_player))] = Role(raw_role)
            else:
                raise ValueError("roles must be a mapping or null")
            raw_generals = scenario.get("generals")
            raw_general_ids = scenario.get("general_ids")
            generals: tuple[str, ...] | None
            if "general_ids" in scenario:
                if raw_generals is None and raw_general_ids is None:
                    generals = None
                elif (
                    isinstance(raw_generals, list)
                    and len(raw_generals) == 8
                    and all(isinstance(name, str) and name.strip() for name in raw_generals)
                    and isinstance(raw_general_ids, list)
                    and len(raw_general_ids) == 8
                    and all(isinstance(item, str) and item.strip() for item in raw_general_ids)
                ):
                    generals = tuple(raw_general_ids)
                else:
                    raise ValueError(
                        "generals and general_ids must both be eight-string lists or null"
                    )
            else:
                if raw_generals is None:
                    generals = None
                elif isinstance(raw_generals, list) and all(
                    isinstance(name, str) for name in raw_generals
                ):
                    generals = tuple(raw_generals)
                else:
                    raise ValueError("generals must be a list of strings or null")
            raw_policy = scenario.get("policy", "uniform")
            if raw_policy not in {"uniform", "structured", "belief"}:
                raise ValueError("policy must be 'uniform', 'structured' or 'belief'")
            return cls(
                seed=document.seed,
                game_id=document.game_id,
                max_phases=scenario["max_phases"],
                max_actions=scenario["max_actions"],
                max_effects=scenario.get("max_effects", DEFAULT_MAX_EFFECTS),
                roles=roles,
                policy=cast(BuiltinPolicy, raw_policy),
                generals=generals,
                select_generals=scenario.get("select_generals", False),
            )
        except (KeyError, TypeError, ValueError) as error:
            raise ReplayMismatch(f"invalid development scenario: {error}") from error


@dataclass(frozen=True, slots=True)
class DevelopmentRun:
    """A development trace and a status kept separate from game victory."""

    status: RunStatus
    trace: TraceDocument
    error: str | None = None


def uniform_policy_factory(game_id: str, player: PlayerId, seed: int) -> Policy:
    """Create isolated reproducible legal-sample policies per seat and game."""

    del game_id
    return UniformPolicy(seed + int(player) * 104729)


def structured_policy_factory(game_id: str, player: PlayerId, seed: int) -> Policy:
    """Create isolated deterministic policies that consume structured action views."""

    del game_id, player, seed
    return StructuredDevelopmentPolicy()


def belief_policy_factory(game_id: str, player: PlayerId, seed: int) -> Policy:
    """Isolate public evidence and identity beliefs for each seat, with no author plugins."""
    del game_id, player, seed
    return BeliefStructuredPolicy()


def _builtin_policy_factory(policy: BuiltinPolicy) -> PolicyFactory:
    if policy == "belief":
        return belief_policy_factory
    if policy == "structured":
        return structured_policy_factory
    return uniform_policy_factory


def _content_manifest(bundle: ContentBundle) -> dict[str, Any]:
    return {
        "version": bundle.version,
        "packages": [
            {"name": pin.name, "version": pin.version, "digest": pin.digest}
            for pin in bundle.packages
        ],
    }


def _resolve_generals(
    config: DevelopmentConfig, bundle: ContentBundle
) -> tuple[GeneralDef, ...] | None:
    if config.generals is None:
        return None
    return tuple(bundle.general(reference) for reference in config.generals)


def _scenario_for(
    config: DevelopmentConfig,
    generals: tuple[GeneralDef, ...] | None,
    cards: tuple[Card, ...],
    bundle: ContentBundle,
) -> dict[str, Any]:
    scenario = config.scenario()
    scenario["provenance"] = deepcopy(implementation_provenance())
    scenario["card_catalog"] = card_catalog(cards)
    scenario["skill_catalog"] = {str(skill.id): skill.display_name for skill in bundle.skills}
    if config.select_generals:
        scenario["draft_pool"] = [
            {
                "id": g.id,
                "name": g.name,
                "faction": g.faction,
                "gender": g.gender,
                "max_health": g.max_health,
                "skills": list(g.initial_skills),
            }
            for g in bundle.generals
        ]
    if generals is not None:
        scenario["generals"] = [general.name for general in generals]
        scenario["general_ids"] = [general.id for general in generals]
    return scenario


def _recorded_scenario_matches(recorded: Mapping[str, Any], expected: Mapping[str, Any]) -> bool:
    if expected.get("select_generals") is True or "environment" in expected:
        return recorded == expected
    # Early fixed-assignment archives have only a placeholder or no content block.
    comparable = dict(recorded)
    if "content" not in comparable or comparable["content"] == "empty-general-package":
        comparable["content"] = expected["content"]
    comparable.setdefault("max_effects", DEFAULT_MAX_EFFECTS)
    if "general_ids" not in comparable:
        comparable["general_ids"] = expected.get("general_ids")
    if "provenance" not in comparable:
        comparable["provenance"] = expected.get("provenance")
    return comparable == expected


def _runtime(
    config: DevelopmentConfig,
    policies: Mapping[PlayerId, Policy],
    replay: TraceDocument | None,
    content: ContentBundle,
    general_defs: tuple[GeneralDef, ...] | None,
    cards: tuple[Card, ...],
    version: str = "development-not-admitted",
):
    rules = RuleBook(content)
    if general_defs is None:
        players = tuple(
            PlayerState(PlayerId(seat), f"seat-{seat}", seat, health=4, max_health=4)
            for seat in range(1, 9)
        )
    else:
        assigned: list[PlayerState] = []
        next_instance = 1
        for seat, general in enumerate(general_defs, start=1):
            skills = []
            for skill in general.initial_skills:
                skills.append(SkillGrant(next_instance, skill))
                next_instance += 1
            assigned.append(
                PlayerState(
                    PlayerId(seat),
                    general.name,
                    seat,
                    health=general.max_health,
                    max_health=general.max_health,
                    skills=skills,
                    faction=general.faction,
                    gender=general.gender,
                    general_id=general.id,
                )
            )
        players = tuple(assigned)
    state = GameState(cards, players)
    state.place_new_cards(tuple(card.id for card in cards), ZoneRef(ZoneKind.DECK))
    recorder = MemoryRecorder()
    policy_oracle = PolicyDecisionOracle(policies)
    playback = Playback(replay) if replay is not None else None
    decision_oracle = policy_oracle if playback is None else playback
    chance_oracle = (
        PlaybackChanceOracle(playback) if playback is not None else SeededChanceOracle(config.seed)
    )
    runtime = GameRuntime(
        game_id=config.game_id,
        rules_version=f"{rules.version};{BASELINE};{version}",
        seed=config.seed,
        state=state,
        scheduler=TurnScheduler(
            ("prepare", "judge", "draw", "play", "discard", "end"),
            tuple(player.id for player in players),
            lambda player: state.players[player].alive,
        ),
        triggers=rules,
        decision_oracle=decision_oracle,
        chance_oracle=chance_oracle,
        recorder=recorder,
        observer=build_production_observation,
    )
    install_standard_military_session(runtime)
    return runtime, rules, recorder, policy_oracle, playback


def _victory_value(victory: Victory | None) -> dict[str, Any] | None:
    if victory is None:
        return None
    return {
        "side": victory.side.value,
        "winners": sorted(int(player) for player in victory.winners),
        "reason": victory.reason.value,
    }


def _draw_value(draw: GameDraw | None) -> dict[str, Any] | None:
    if draw is None:
        return None
    return {
        "reason": draw.reason,
        "requested_cards": draw.requested_cards,
        "available_cards": draw.available_cards,
        "purpose": draw.purpose,
    }


async def _execute(runtime: GameRuntime, config: DevelopmentConfig) -> GameLoopResult:
    await setup_identity_game(runtime, roles=config.roles, select_generals=config.select_generals)
    return await run_game(
        runtime,
        max_phases=config.max_phases,
        max_actions=config.max_actions,
    )


def validate_draft_content(content: ContentBundle) -> None:
    """Use production setup's own pool validator without dealing or choosing."""
    config = DevelopmentConfig(select_generals=True)
    policies = {
        PlayerId(seat): belief_policy_factory(config.game_id, PlayerId(seat), config.seed)
        for seat in range(1, 9)
    }
    runtime, *_ = _runtime(config, policies, None, content, None, build_target_deck())
    _general_selection_pool(runtime)


def run_development_game(
    config: DevelopmentConfig,
    policy_factory: PolicyFactory | None = None,
    *,
    content: ContentBundle | None = None,
    replay: TraceDocument | None = None,
) -> DevelopmentRun:
    """Run a production-rule identity game, preserving failures as statuses.

    ``content`` is an already-resolved immutable extension snapshot. When
    ``config.generals`` is set, each seat receives the named compiled general,
    its max health, faction/gender metadata and skill grants before identity
    setup. The same content snapshot is required again for replay; its exact
    pins are part of the recorded rules version.
    """

    return _run_identity_game(
        config, policy_factory, content=content, replay=replay, reference=None
    )


def _run_identity_game(
    config: DevelopmentConfig,
    policy_factory: PolicyFactory | None,
    *,
    content: ContentBundle | None,
    replay: TraceDocument | None,
    reference: dict[str, Any] | None,
    environment: dict[str, Any] | None = None,
) -> DevelopmentRun:
    """Shared executor. Only the gated reference runner supplies a release manifest."""
    if content is not None and not isinstance(content, ContentBundle):
        raise TypeError("content must be a ContentBundle or None")
    bundle = ContentRegistry().resolve() if content is None else content
    if config.select_generals and not bundle.generals:
        raise ValueError("private draft requires a general pool, e.g. --extension generals")
    if replay is not None and replay.schema_version != SCHEMA_VERSION:
        raise ReplayMismatch(
            f"unsupported trace schema version {replay.schema_version}; expected {SCHEMA_VERSION}"
        )
    if (
        replay is not None
        and replay.outcome is not None
        and replay.outcome.get("status")
        in {
            "invalid-policy",
            "rule-violation",
            "simulation-error",
        }
    ):
        raise ReplayMismatch("failed development runs do not have a replayable decision stream")
    factory = _builtin_policy_factory(config.policy) if policy_factory is None else policy_factory
    policies = {
        PlayerId(seat): factory(config.game_id, PlayerId(seat), config.seed) for seat in range(1, 9)
    }
    general_defs = _resolve_generals(config, bundle)
    cards = build_target_deck()
    scenario = _scenario_for(config, general_defs, cards, bundle)
    scenario["content"] = _content_manifest(bundle)
    version = "development-not-admitted"
    if environment is not None:
        if reference is not None:
            raise ValueError("development environments cannot override the reference release")
        scenario["environment"] = deepcopy(environment)
    if reference is not None:
        if not config.select_generals or config.roles is not None or config.policy != "belief":
            raise ValueError("reference runs require the full private draft and random identities")
        version = reference["ruleset_version"]
        scenario.update(mode="reference-identity", reference=deepcopy(reference))
    if replay is not None and (
        replay.game_id != config.game_id
        or replay.seed != config.seed
        or not _recorded_scenario_matches(replay.scenario, scenario)
    ):
        raise ReplayMismatch("identity replay config does not match the recorded scenario")
    runtime, _rules, recorder, oracle, playback = _runtime(
        config, policies, replay, bundle, general_defs, cards, version
    )
    initial_state = runtime.state.snapshot()
    if replay is not None:
        if replay.rules_version != runtime.rules_version:
            raise ReplayMismatch("identity replay rules version differs")
        if replay.policies != oracle.versions:
            raise ReplayMismatch("identity replay policy versions differ")
        if replay.initial_state != initial_state:
            raise ReplayMismatch("identity replay initial state differs")
    outcome: dict[str, Any]
    status: RunStatus
    error_message: str | None = None
    try:
        driven = run_rule_program(
            runtime,
            _execute(runtime, config),
            max_steps=config.max_effects,
        )
        if isinstance(driven, Terminated):
            if runtime.terminal is None:
                raise RuntimeError("terminal result is missing from the runtime")
            progress = standard_military_state(runtime).loop_progress
            alive = tuple(player.id for player in runtime.state.players.values() if player.alive)
            if isinstance(driven.value, GameDraw):
                loop_result = GameLoopResult(
                    "draw",
                    progress.phases_played,
                    progress.turns_started,
                    progress.actions_taken,
                    alive,
                    draw=driven.value,
                )
            elif isinstance(driven.value, Victory):
                loop_result = GameLoopResult(
                    "identity_victory",
                    progress.phases_played,
                    progress.turns_started,
                    progress.actions_taken,
                    alive,
                    victory=driven.value,
                )
            else:
                raise RuntimeError(f"unsupported terminal result {type(driven.value).__name__}")
        elif isinstance(driven, Completed):
            loop_result = driven.value
        else:  # pragma: no cover
            raise RuntimeError("unreachable driver outcome")
        problems = runtime.state.invariant_violations()
        if problems:
            msg = "state invariants violated: " + "; ".join(problems)
            raise RuntimeError(msg)
        status = (
            "capped"
            if loop_result.stop_reason in {"max_phases", "max_actions"}
            else "reference-terminal"
            if reference is not None
            else "development-terminal"
        )
        outcome = {
            "status": status,
            "stop_reason": loop_result.stop_reason,
            "phases_played": loop_result.phases_played,
            "turns_started": loop_result.turns_started,
            "actions_taken": loop_result.actions_taken,
            "alive": [int(player) for player in loop_result.alive],
            "victory": _victory_value(loop_result.victory),
            "draw": _draw_value(loop_result.draw),
        }
    except StepBudgetExceeded:
        problems = runtime.state.invariant_violations()
        if problems:
            status = "simulation-error"
            error_message = "state invariants violated after effect budget: " + "; ".join(problems)
            outcome = {"status": status, "error": error_message}
        else:
            progress = standard_military_state(runtime).loop_progress
            alive = tuple(player.id for player in runtime.state.players.values() if player.alive)
            status = "capped"
            outcome = {
                "status": status,
                "stop_reason": "max_effects",
                "phases_played": progress.phases_played,
                "turns_started": progress.turns_started,
                "actions_taken": progress.actions_taken,
                "alive": [int(player) for player in alive],
                "victory": None,
                "draw": None,
                "effect_budget": config.max_effects,
                "effects_interpreted": config.max_effects,
            }
    except DecisionRejectedError as error:
        status = "invalid-policy"
        error_message = f"decision {error.decision_id}: {error.reason}"
        outcome = {"status": status, "error": error_message}
    except (RuleViolation, ModifierConflict) as error:
        status = "rule-violation"
        error_message = str(error)
        outcome = {"status": status, "error": error_message}
    except ReplayMismatch:
        raise
    except Exception as error:
        status = "simulation-error"
        error_message = f"{type(error).__name__}: {error}"
        outcome = {"status": status, "error": error_message}

    trace = TraceDocument(
        game_id=config.game_id,
        rules_version=runtime.rules_version,
        seed=config.seed,
        policies=oracle.versions,
        initial_state=initial_state,
        records=recorder.ordered(),
        final_state=runtime.state.snapshot(),
        outcome=outcome,
        scenario=scenario,
    )
    if replay is not None:
        assert playback is not None
        if replay.outcome is None:
            raise ReplayMismatch("failed development runs do not have a replayable decision stream")
        playback.verify_consumed()
        if trace.records != replay.records:
            raise ReplayMismatch("production replay record stream differs")
        if trace.final_state != replay.final_state:
            raise ReplayMismatch("production replay final state differs")
        if trace.outcome != replay.outcome:
            raise ReplayMismatch("production replay outcome differs")
    return DevelopmentRun(status, trace, error_message)


def run_development_batch(
    configs: tuple[DevelopmentConfig, ...],
    policy_factory: PolicyFactory | None = None,
    *,
    content: ContentBundle | None = None,
) -> tuple[DevelopmentRun, ...]:
    """Run each config with fresh policy instances and preserve every status."""

    return tuple(
        run_development_game(config, policy_factory, content=content) for config in configs
    )


__all__ = [
    "DEFAULT_MAX_EFFECTS",
    "DevelopmentConfig",
    "DevelopmentRun",
    "PolicyFactory",
    "RunStatus",
    "belief_policy_factory",
    "run_development_batch",
    "run_development_game",
    "structured_policy_factory",
    "uniform_policy_factory",
]
