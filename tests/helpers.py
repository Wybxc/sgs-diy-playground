from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.effects import Completed
from sgs.engine.randomness import SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import Card, ZoneKind, ZoneRef
from sgs.rules.domain.interpreter import run_rule_program
from sgs.rules.fixture.rules import make_rulebook, make_scheduler, make_state
from sgs.rules.fixture.session import install_fixture_session
from sgs.rules.sdk.content import ContentBundle
from sgs.rules.sdk.registry import RuleBook
from sgs.simulation.runner import build_observation
from sgs.strategy.policies import DemoPolicy
from sgs.strategy.sdk.oracle import PolicyDecisionOracle
from sgs.strategy.sdk.policy import Policy
from sgs.trace.recorder import MemoryRecorder

Chooser = Callable[[Observation, DecisionRequest, ChoiceView], Selection]


class ScriptedPolicy:
    policy_id = "test-script"
    version = "1"

    def __init__(self, chooser: Chooser) -> None:
        self._chooser = chooser

    async def decide(
        self, observation: Observation, request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        return self._chooser(observation, request, choice)


def first_option(choice: ChoiceView) -> Selection:
    if choice.kind in ("options", "subset"):
        return pick(choice.options[0].handle)
    return pick(choice.children[0].options[0].handle)


def demo_policies() -> dict[PlayerId, Policy]:
    return {PlayerId(1): DemoPolicy(1), PlayerId(2): DemoPolicy(2)}


def build_runtime(
    *,
    generals: tuple[str, str] = ("关羽", "张飞"),
    cards: tuple[Card, ...] | None = None,
    hands: Mapping[int, tuple[int, ...]] | None = None,
    policies: Mapping[PlayerId, Policy] | None = None,
    seed: int = 7,
    bundle: ContentBundle | None = None,
) -> tuple[GameRuntime, RuleBook, MemoryRecorder]:
    rules = make_rulebook(bundle)
    state = make_state(cards, generals=generals, rules=rules)
    if hands:
        for player, card_ids in hands.items():
            state.move_cards(
                tuple(CardId(card) for card in card_ids),
                ZoneRef(ZoneKind.HAND, PlayerId(player)),
            )
    recorder = MemoryRecorder()
    chosen = demo_policies() if policies is None else policies
    runtime = GameRuntime(
        game_id="test",
        rules_version=rules.version,
        seed=seed,
        state=state,
        scheduler=make_scheduler(state),
        triggers=rules,
        decision_oracle=PolicyDecisionOracle(chosen),
        chance_oracle=SeededChanceOracle(seed),
        recorder=recorder,
        observer=build_observation,
    )
    install_fixture_session(runtime)
    return runtime, rules, recorder


async def _await_program(program: Awaitable[Any]) -> Any:
    return await program


def drive(runtime: GameRuntime, program: Awaitable[Any]) -> Any:
    """Drive one-shot effects in any awaitable, including lazy domain Actions."""

    if runtime.domain_session is None:
        install_fixture_session(runtime)
    outcome = run_rule_program(runtime, _await_program(program))
    if isinstance(outcome, Completed):
        return outcome.value
    return outcome.value


def enter_play(runtime: GameRuntime, player: int = 1, turn: int = 1) -> None:
    runtime.set_phase_context(turn, PlayerId(player), "play")
