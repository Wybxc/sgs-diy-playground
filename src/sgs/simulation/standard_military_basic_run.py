"""Scripted runs and from-start replay for the nonformal target-deck prototype.

The caller's public actions are explicit scenario commands, not decisions.
Policies still answer only through the prototype's ordinary observation and
choice handles. A run records engine state/event/decision records in the
existing Trace v6 envelope plus a prototype-specific outcome snapshot. Replay
re-executes the same trusted rules and commands from setup, taking decision
answers only from the log and checking each request, the full record stream,
invariants, final state and outcome. This runner is not formal-mode admission.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields, is_dataclass
from enum import Enum
from typing import Any, Literal, cast

from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.trace import SCHEMA_VERSION, TraceDocument
from sgs.effects import run
from sgs.engine.errors import DecisionRejectedError
from sgs.engine.runtime import RuleEffectHandler
from sgs.engine.state import Card, Suit
from sgs.rules.identity import Role
from sgs.strategy.sdk.policy import Policy
from sgs.trace.replay import Playback, PlaybackChanceOracle, ReplayMismatch

from .runner import SimulationError
from .standard_military_basic_use import (
    PROTOTYPE_RULES_VERSION,
    BasicUsePrototype,
    BasicUseResult,
    UseRejected,
)

PROTOTYPE_SCENARIO = "standard_military.basic_use.prototype"
"""Scenario discriminator written into ``TraceDocument.scenario``."""

type PrototypeActionName = Literal[
    "enter_play",
    "use_slash",
    "use_duel",
    "use_dismantle",
    "use_snatch",
    "use_wine",
    "use_peach",
    "use_insight",
    "use_equip",
]
_ACTIONS: frozenset[str] = frozenset(
    {
        "enter_play",
        "use_slash",
        "use_duel",
        "use_dismantle",
        "use_snatch",
        "use_wine",
        "use_peach",
        "use_insight",
        "use_equip",
    }
)
_CARD_ONLY: frozenset[str] = frozenset({"use_wine", "use_peach", "use_insight", "use_equip"})
_TARGETED: frozenset[str] = frozenset({"use_slash", "use_duel", "use_dismantle", "use_snatch"})


def _is_plain_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


@dataclass(frozen=True, slots=True)
class PrototypeAction:
    """One externally chosen prototype command in a serializable run script.

    ``enter_play`` requires ``turn`` and forbids ``card``/``target``. Wine,
    Peach and Insight require only ``card``. The four targeted card actions
    require both ``card`` and ``target``. The runner validates the command
    shape before execution; legality (actor, ownership, phase, range, table
    support and terminal state) is still decided only by the real prototype.
    """

    action: PrototypeActionName
    player: PlayerId
    card: CardId | None = None
    target: PlayerId | None = None
    turn: int | None = None

    def __post_init__(self) -> None:
        if self.action not in _ACTIONS:
            raise ValueError(f"unknown prototype action {self.action!r}")
        for label, value in (
            ("player", self.player),
            ("card", self.card),
            ("target", self.target),
            ("turn", self.turn),
        ):
            if value is not None and not _is_plain_int(value):
                raise ValueError(f"prototype action {label} must be an integer or null")
        if not _is_plain_int(self.player):
            raise ValueError("prototype action requires an integer player")
        if self.action == "enter_play":
            if self.turn is None or self.card is not None or self.target is not None:
                raise ValueError("enter_play needs turn and forbids card/target")
        elif self.action in _CARD_ONLY:
            if self.card is None or self.target is not None or self.turn is not None:
                raise ValueError(f"{self.action} needs card only")
        elif self.card is None or self.target is None or self.turn is not None:
            raise ValueError(f"{self.action} needs card and target, not turn")

    def to_dict(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "player": int(self.player),
            "card": None if self.card is None else int(self.card),
            "target": None if self.target is None else int(self.target),
            "turn": self.turn,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> PrototypeAction:
        """Parse one command; reject unknown keys and non-integer identities."""

        expected = {"action", "player", "card", "target", "turn"}
        unknown = set(data) - expected
        if unknown:
            raise ValueError(f"unknown prototype action keys {sorted(unknown)!r}")
        raw_action = data.get("action")
        if not isinstance(raw_action, str) or raw_action not in _ACTIONS:
            raise ValueError(f"unknown prototype action {raw_action!r}")
        raw_player = data.get("player")
        if not _is_plain_int(raw_player):
            raise ValueError("prototype action player must be an integer")
        values: dict[str, int | None] = {}
        for key in ("card", "target", "turn"):
            raw = data.get(key)
            if raw is not None and not _is_plain_int(raw):
                raise ValueError(f"prototype action {key} must be an integer or null")
            values[key] = raw
        return cls(
            action=cast(PrototypeActionName, raw_action),
            player=PlayerId(cast(int, raw_player)),
            card=None if values["card"] is None else CardId(values["card"]),
            target=None if values["target"] is None else PlayerId(values["target"]),
            turn=values["turn"],
        )


@dataclass(frozen=True, slots=True)
class PrototypeConfig:
    """Reproducible prototype setup plus the external action script."""

    seed: int = 7
    game_id: str = "standard-military-basic-use-prototype"
    players: int = 3
    deal: int = 4
    deck: tuple[Card, ...] | None = None
    roles: Mapping[PlayerId, Role] | None = None
    actions: tuple[PrototypeAction, ...] = ()

    def to_scenario(self) -> dict[str, Any]:
        return {
            "prototype": PROTOTYPE_SCENARIO,
            "players": self.players,
            "deal": self.deal,
            "roles": None
            if self.roles is None
            else {
                str(int(player)): role.value
                for player, role in sorted(self.roles.items(), key=lambda item: int(item[0]))
            },
            "cards": None
            if self.deck is None
            else [
                {"id": int(card.id), "name": card.name, "suit": card.suit, "rank": card.rank}
                for card in self.deck
            ],
            "actions": [action.to_dict() for action in self.actions],
        }

    @classmethod
    def from_document(cls, document: TraceDocument) -> PrototypeConfig:
        scenario = document.scenario
        if scenario.get("prototype") != PROTOTYPE_SCENARIO:
            raise ReplayMismatch("trace does not contain a target-deck prototype scenario")
        try:
            players = scenario["players"]
            deal = scenario["deal"]
            if not _is_plain_int(players) or not _is_plain_int(deal):
                raise ValueError("players and deal must be integers")
            raw_roles = scenario.get("roles")
            roles: dict[PlayerId, Role] | None
            if raw_roles is None:
                roles = None
            elif isinstance(raw_roles, dict):
                roles = {}
                for raw_player, raw_role in raw_roles.items():
                    if not isinstance(raw_player, str) or not isinstance(raw_role, str):
                        raise ValueError("roles must map numeric seat strings to role names")
                    roles[PlayerId(int(raw_player))] = Role(raw_role)
            else:
                raise ValueError("roles must be a mapping or null")
            raw_cards = scenario.get("cards")
            deck: tuple[Card, ...] | None
            if raw_cards is None:
                deck = None
            elif isinstance(raw_cards, list):
                parsed: list[Card] = []
                for raw in raw_cards:
                    if not isinstance(raw, dict):
                        raise ValueError("each card row must be a mapping")
                    card_id, name = raw["id"], raw["name"]
                    suit, rank = raw["suit"], raw["rank"]
                    if not _is_plain_int(card_id) or not _is_plain_int(rank):
                        raise ValueError("card id and rank must be integers")
                    if not isinstance(name, str) or not isinstance(suit, str):
                        raise ValueError("card name and suit must be strings")
                    parsed.append(Card(CardId(card_id), name, cast(Suit, suit), rank))
                deck = tuple(parsed)
            else:
                raise ValueError("cards must be a list or null")
            raw_actions = scenario["actions"]
            if not isinstance(raw_actions, list):
                raise ValueError("actions must be a list")
            actions = tuple(PrototypeAction.from_dict(item) for item in raw_actions)
        except (KeyError, TypeError, ValueError) as error:
            raise ReplayMismatch(f"invalid prototype scenario: {error}") from error
        return cls(
            seed=document.seed,
            game_id=document.game_id,
            players=players,
            deal=deal,
            deck=deck,
            roles=roles,
            actions=actions,
        )


@dataclass
class PrototypeRun:
    """The live prototype, its canonical trace, and typed action results."""

    table: BasicUsePrototype
    document: TraceDocument
    results: tuple[BasicUseResult, ...]


def _json_value(value: Any) -> Any:
    """Convert prototype result values to canonical, JSON-native trace data."""

    if isinstance(value, Enum):
        return _json_value(value.value)
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (tuple, list)):
        return [_json_value(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return [_json_value(item) for item in sorted(value, key=repr)]
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    if is_dataclass(value) and not isinstance(value, type):
        return {field.name: _json_value(getattr(value, field.name)) for field in fields(value)}
    raise TypeError(f"prototype outcome cannot be represented as trace JSON: {type(value)!r}")


def _outcome(table: BasicUsePrototype, results: tuple[BasicUseResult, ...]) -> dict[str, Any]:
    return {
        "results": [_json_value(result) for result in results],
        "victory": None if table.victory is None else _json_value(table.victory),
        "identity_deaths": [_json_value(item) for item in table.identity_deaths],
    }


async def _perform(table: BasicUsePrototype, command: PrototypeAction) -> BasicUseResult | None:
    action = command.action
    player = command.player
    if action == "enter_play":
        # Shape validation guarantees a non-null integer turn for this action.
        assert command.turn is not None
        table.enter_play(command.turn, player)
        return None
    if action in _CARD_ONLY:
        assert command.card is not None
        if action == "use_wine":
            return await table.use_wine(player, command.card)
        if action == "use_peach":
            return await table.use_peach(player, command.card)
        if action == "use_equip":
            return await table.use_equip(player, command.card)
        return await table.use_insight(player, command.card)
    assert command.card is not None and command.target is not None
    if action == "use_slash":
        return await table.use_slash(player, command.card, command.target)
    if action == "use_duel":
        return await table.use_duel(player, command.card, command.target)
    if action == "use_dismantle":
        return await table.use_dismantle(player, command.card, command.target)
    return await table.use_snatch(player, command.card, command.target)


async def _execute(
    table: BasicUsePrototype, actions: tuple[PrototypeAction, ...]
) -> tuple[BasicUseResult, ...]:
    results: list[BasicUseResult] = []
    for command in actions:
        result = await _perform(table, command)
        if result is not None:
            results.append(result)
    return tuple(results)


def _check_invariants(table: BasicUsePrototype) -> None:
    problems = table.state.invariant_violations()
    if problems:
        raise SimulationError("prototype state invariants violated: " + "; ".join(problems))


def run_prototype_game(
    config: PrototypeConfig, policies: Mapping[PlayerId, Policy]
) -> PrototypeRun:
    """Execute the public action script with real policies and record Trace v6."""

    table = BasicUsePrototype(
        policies,
        players=config.players,
        deck=config.deck,
        seed=config.seed,
        deal=config.deal,
        roles=config.roles,
        game_id=config.game_id,
    )
    initial_state = table.state.snapshot()
    results = run(_execute(table, config.actions), RuleEffectHandler(table.runtime))
    _check_invariants(table)
    document = TraceDocument(
        game_id=config.game_id,
        rules_version=PROTOTYPE_RULES_VERSION,
        seed=config.seed,
        policies=table.policy_versions,
        initial_state=initial_state,
        records=table.recorder.ordered(),
        final_state=table.state.snapshot(),
        outcome=_outcome(table, results),
        scenario=config.to_scenario(),
    )
    return PrototypeRun(table, document, results)


def replay_prototype(document: TraceDocument) -> PrototypeRun:
    """Rerun prototype rules/actions from setup, answering only from the log.

    The log supplies decision selections and chance values; the caller's
    script commands and real rule code are re-executed. Any different request,
    unused/extra recorded answer, record divergence, invariant violation,
    final state or outcome difference is a :class:`ReplayMismatch`.
    """

    if document.schema_version != SCHEMA_VERSION:
        raise ReplayMismatch(
            f"unsupported trace schema version {document.schema_version}; expected {SCHEMA_VERSION}"
        )
    if document.rules_version != PROTOTYPE_RULES_VERSION:
        raise ReplayMismatch(
            f"rules version mismatch: trace needs {document.rules_version}, "
            f"this build provides {PROTOTYPE_RULES_VERSION}"
        )
    config = PrototypeConfig.from_document(document)
    playback = Playback(document)
    try:
        table = BasicUsePrototype(
            players=config.players,
            deck=config.deck,
            seed=config.seed,
            deal=config.deal,
            roles=config.roles,
            game_id=config.game_id,
            decision_oracle=playback,
            chance_oracle=PlaybackChanceOracle(playback),
        )
    except (ValueError, TypeError) as error:
        raise ReplayMismatch(f"invalid prototype setup: {error}") from error
    if table.state.snapshot() != document.initial_state:
        raise ReplayMismatch("replayed initial state differs from the recorded initial state")
    try:
        results = run(_execute(table, config.actions), RuleEffectHandler(table.runtime))
    except DecisionRejectedError as error:
        msg = f"recorded decision {error.decision_id} is not legal on replay: {error.reason}"
        raise ReplayMismatch(msg) from error
    except UseRejected as error:
        # A selection copied from the log is still revalidated by the rules.
        # If it changes state so that a recorded later command is illegal, that
        # is replay divergence, not a legitimate prototype outcome.
        raise ReplayMismatch(f"replayed scripted action became illegal: {error}") from error
    playback.verify_consumed()
    _check_invariants(table)
    records = table.recorder.ordered()
    if records != document.records:
        index = next(
            (
                position
                for position, (actual, expected) in enumerate(
                    zip(records, document.records, strict=False)
                )
                if actual != expected
            ),
            min(len(records), len(document.records)),
        )
        actual_kind = records[index].kind if index < len(records) else "missing"
        expected_kind = document.records[index].kind if index < len(document.records) else "missing"
        msg = (
            f"replay diverged from the log at record {index + 1}: "
            f"replayed {actual_kind}, recorded {expected_kind}"
        )
        raise ReplayMismatch(msg)
    if table.state.snapshot() != document.final_state:
        raise ReplayMismatch("replayed final state differs from the recorded final state")
    if _outcome(table, results) != document.outcome:
        raise ReplayMismatch("replayed prototype outcome differs from the recorded outcome")
    return PrototypeRun(table, document, results)


__all__ = [
    "PROTOTYPE_SCENARIO",
    "PrototypeAction",
    "PrototypeConfig",
    "PrototypeRun",
    "replay_prototype",
    "run_prototype_game",
]
