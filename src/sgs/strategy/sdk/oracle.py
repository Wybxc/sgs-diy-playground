from __future__ import annotations

from collections.abc import Mapping

from sgs.contracts.choice import ChoiceView, Selection
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation

from .policy import Policy, run_policy


class PolicyDecisionOracle:
    """Routes each public decision to that player's policy in a separate driver."""

    def __init__(self, policies: Mapping[PlayerId, Policy]) -> None:
        self._policies = dict(policies)

    @property
    def versions(self) -> dict[str, str]:
        return {
            str(int(player)): f"{policy.policy_id}@{policy.version}"
            for player, policy in self._policies.items()
        }

    def answer(
        self, request: DecisionRequest, observation: Observation, view: ChoiceView
    ) -> Selection:
        player = request.context.player
        policy = self._policies.get(player)
        if policy is None:
            msg = f"no policy registered for player {player}"
            raise LookupError(msg)
        return run_policy(policy, observation, request, view)
