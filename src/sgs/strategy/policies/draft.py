"""Public identity policy with explicit general-selection tie handling."""

from __future__ import annotations

from dataclasses import replace
from random import Random
from typing import Literal

from sgs.contracts.choice import ChoiceView, Selection
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.strategy.content import StrategyBundle

from .belief import BeliefStructuredPolicy

type DraftMode = Literal["first", "uniform"]


class DraftBeliefPolicy(BeliefStructuredPolicy):
    """Break an unpriced draft tie within this seat's own visible offer.

    Shuffle just the presentation order inside the policy. Handles, normal
    scores, evidence and fallback reporting still use the shared policy.
    The dedicated RNG is never used for play, deck order or identity draws.
    """

    def __init__(
        self,
        mode: DraftMode,
        *,
        draft_rng: Random,
        bundle: StrategyBundle | None = None,
        identity_weight: float = 18,
    ) -> None:
        super().__init__(bundle, identity_weight=identity_weight)
        if mode not in ("first", "uniform"):
            raise ValueError("invalid general selection policy")
        self._draft_mode = mode
        self._draft_rng = draft_rng

    @property
    def version(self) -> str:
        return f"{super().version}+draft@1/{self._draft_mode}"

    async def decide(
        self, observation: Observation, request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        if (
            self._draft_mode == "uniform"
            and request.context.reason == "standard_military.identity/select-general"
            and request.context.player == observation.observer
            and choice.kind == "options"
            and not choice.opaque_constraints
            and len(choice.options) > 1
            and all(
                opt.action is None
                and any(
                    prop.name == "general_id" and isinstance(prop.value, str)
                    for prop in opt.properties
                )
                for opt in choice.options
            )
        ):
            options = list(choice.options)
            self._draft_rng.shuffle(options)
            choice = replace(choice, options=tuple(options))
        return await super().decide(observation, request, choice)
