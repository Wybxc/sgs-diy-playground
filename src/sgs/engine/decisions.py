from __future__ import annotations

from typing import Protocol

from sgs.contracts.choice import ChoiceView, Selection
from sgs.contracts.observation import DecisionRequest, Observation


class DecisionOracle(Protocol):
    """Answers a public decision request on behalf of a policy or a log."""

    def answer(
        self, request: DecisionRequest, observation: Observation, view: ChoiceView
    ) -> Selection: ...


class ChanceOracle(Protocol):
    """Returns the next integer of a named random stream or replays one."""

    def answer(self, stream: str, lower: int, upper: int, purpose: str) -> int: ...
