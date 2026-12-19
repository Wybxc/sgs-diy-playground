from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, cast

from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.trace import TraceDocument
from sgs.engine.errors import DecisionRejectedError
from sgs.engine.randomness import SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import Card, Suit
from sgs.rules.domain.interpreter import run_rule_program
from sgs.rules.fixture.constants import (
    BASE_HAND_LIMIT_KEY,
    DISCARD_PHASE,
    EVADE,
    INSIGHT,
    MEND,
    STRIKE,
)
from sgs.rules.fixture.rules import (
    DECK,
    build_observation,
    make_rulebook,
    make_scheduler,
    make_state,
    play_fixture_game,
)
from sgs.rules.fixture.session import install_fixture_session
from sgs.rules.sdk.registry import RuleBook
from sgs.strategy.sdk.oracle import PolicyDecisionOracle
from sgs.strategy.sdk.policy import Policy
from sgs.trace.recorder import MemoryRecorder
from sgs.trace.replay import Playback, PlaybackChanceOracle, ReplayMismatch


class SimulationError(Exception):
    """A game could not complete for a reason other than a policy decision."""


@dataclass(frozen=True)
class FixtureConfig:
    seed: int = 7
    game_id: str = "fixture-demo"
    generals: tuple[str, str] = ("关羽", "张飞")
    cards: tuple[Card, ...] | None = None
    initial_hand: int = 4
    shuffle: bool = True

    def __post_init__(self) -> None:
        if len(self.generals) != 2:
            msg = "the fixture is a two-player duel"
            raise ValueError(msg)
        if self.initial_hand < 0:
            msg = "initial hand size cannot be negative"
            raise ValueError(msg)

    def to_scenario(self) -> dict[str, Any]:
        return {
            "fixture": "runtime-duel",
            "generals": list(self.generals),
            "initial_hand": self.initial_hand,
            "shuffle": self.shuffle,
            "cards": None
            if self.cards is None
            else [
                {"id": int(card.id), "name": card.name, "suit": card.suit, "rank": card.rank}
                for card in self.cards
            ],
        }

    @classmethod
    def from_document(cls, document: TraceDocument) -> FixtureConfig:
        scenario = document.scenario
        if scenario.get("fixture") != "runtime-duel":
            msg = "trace does not contain a runtime-duel scenario"
            raise ReplayMismatch(msg)
        raw_cards = scenario.get("cards")
        cards: tuple[Card, ...] | None
        if raw_cards is None:
            cards = None
        else:
            cards = tuple(
                Card(
                    CardId(int(raw["id"])),
                    str(raw["name"]),
                    cast(Suit, raw["suit"]),
                    int(raw["rank"]),
                )
                for raw in raw_cards
            )
        generals = tuple(str(name) for name in scenario["generals"])
        if len(generals) != 2:
            msg = "recorded fixture scenario does not have two generals"
            raise ReplayMismatch(msg)
        return cls(
            seed=document.seed,
            game_id=document.game_id,
            generals=(generals[0], generals[1]),
            cards=cards,
            initial_hand=int(scenario["initial_hand"]),
            shuffle=bool(scenario["shuffle"]),
        )


@dataclass
class FixtureRun:
    runtime: GameRuntime
    rules: RuleBook
    document: TraceDocument


async def _execute(config: FixtureConfig, runtime: GameRuntime, rules: RuleBook) -> dict[str, Any]:
    if config.shuffle:
        await runtime.shuffle_zone(DECK, reason="setup: shuffle deck")
    for player in tuple(runtime.state.players):
        if config.initial_hand:
            await runtime.draw_cards(player, config.initial_hand, reason="setup: initial hand")
    return await play_fixture_game(runtime, rules)


def _check_invariants(runtime: GameRuntime) -> None:
    problems = runtime.state.invariant_violations()
    if problems:
        msg = "state invariants violated: " + "; ".join(problems)
        raise SimulationError(msg)


def run_fixture_game(
    config: FixtureConfig,
    policies: Mapping[PlayerId, Policy],
) -> FixtureRun:
    rules = make_rulebook()
    state = make_state(config.cards, generals=config.generals, rules=rules)
    recorder = MemoryRecorder()
    oracle = PolicyDecisionOracle(policies)
    runtime = GameRuntime(
        game_id=config.game_id,
        rules_version=rules.version,
        seed=config.seed,
        state=state,
        scheduler=make_scheduler(state),
        triggers=rules,
        decision_oracle=oracle,
        chance_oracle=SeededChanceOracle(config.seed),
        recorder=recorder,
        observer=build_observation,
    )
    install_fixture_session(runtime)
    initial_state = state.snapshot()
    driven = run_rule_program(runtime, _execute(config, runtime, rules))
    outcome = driven.value
    _check_invariants(runtime)
    document = TraceDocument(
        game_id=config.game_id,
        rules_version=rules.version,
        seed=config.seed,
        policies=oracle.versions,
        initial_state=initial_state,
        records=recorder.ordered(),
        final_state=state.snapshot(),
        outcome=outcome,
        scenario=config.to_scenario(),
    )
    return FixtureRun(runtime, rules, document)


def replay_fixture(document: TraceDocument) -> FixtureRun:
    """Rerun real rule code from the initial setup, taking answers only from the log."""

    rules = make_rulebook()
    if document.rules_version != rules.version:
        msg = (
            f"rules version mismatch: trace needs {document.rules_version}, "
            f"this build provides {rules.version}"
        )
        raise ReplayMismatch(msg)
    config = FixtureConfig.from_document(document)
    state = make_state(config.cards, generals=config.generals, rules=rules)
    recorder = MemoryRecorder()
    playback = Playback(document)
    runtime = GameRuntime(
        game_id=config.game_id,
        rules_version=rules.version,
        seed=document.seed,
        state=state,
        scheduler=make_scheduler(state),
        triggers=rules,
        decision_oracle=playback,
        chance_oracle=PlaybackChanceOracle(playback),
        recorder=recorder,
        observer=build_observation,
    )
    install_fixture_session(runtime)
    try:
        driven = run_rule_program(runtime, _execute(config, runtime, rules))
        outcome = driven.value
    except DecisionRejectedError as error:
        msg = f"recorded decision {error.decision_id} is not legal on replay: {error.reason}"
        raise ReplayMismatch(msg) from error
    playback.verify_consumed()
    _check_invariants(runtime)
    records = recorder.ordered()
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
    if state.snapshot() != document.final_state:
        raise ReplayMismatch("replayed final state differs from the recorded final state")
    if outcome != document.outcome:
        raise ReplayMismatch("replayed outcome differs from the recorded outcome")
    return FixtureRun(runtime, rules, document)


# Names re-exported for rules and tests that inspect card fixtures.
__all__ = [
    "BASE_HAND_LIMIT_KEY",
    "DISCARD_PHASE",
    "EVADE",
    "INSIGHT",
    "MEND",
    "STRIKE",
    "FixtureConfig",
    "FixtureRun",
    "SimulationError",
    "replay_fixture",
    "run_fixture_game",
]
