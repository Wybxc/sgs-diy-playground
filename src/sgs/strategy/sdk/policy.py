from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from sgs.contracts.choice import ChoiceView, Selection
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.effects import Effect, UnhandledEffectError, run


class Policy(Protocol):
    @property
    def policy_id(self) -> str: ...

    @property
    def version(self) -> str: ...

    async def decide(
        self, observation: Observation, request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        """Return only a Selection built from handles visible in ``choice``."""
        ...


@dataclass(frozen=True)
class StrategyMemory(Effect[object]):
    """Placeholder strategy-side effect for per-game private memory.

    It deliberately does not exist in the rule handler's vocabulary. Future
    policy middleware may answer it without ever exposing engine state.
    """

    namespace: str


class PolicyHandler:
    """Handles only strategy-side effects, never rule choices or randomness."""

    def handle(self, effect: Effect[object]) -> object:
        msg = f"strategy handler has no implementation for {type(effect).__name__}"
        raise UnhandledEffectError(msg)


def run_policy(
    policy: Policy, observation: Observation, request: DecisionRequest, choice: ChoiceView
) -> Selection:
    """Drive a policy with its own effect handler.

    Passing on a rule Choose to a policy handler fails because the two effect
    vocabularies are disjoint.
    """

    return run(policy.decide(observation, request, choice), PolicyHandler())
