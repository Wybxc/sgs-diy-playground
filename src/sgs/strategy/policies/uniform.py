from __future__ import annotations

import random

from sgs.contracts.choice import ChoiceView, Selection
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.strategy.sdk.view import sample_view


class UniformPolicy:
    """Legal-sample fallback that uses a private RNG, never the game RNG."""

    policy_id = "uniform"
    version = "1"

    def __init__(self, seed: int = 0) -> None:
        self._rng = random.Random(seed)

    async def decide(
        self, observation: Observation, request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        del observation, request
        return sample_view(choice, self._rng)
