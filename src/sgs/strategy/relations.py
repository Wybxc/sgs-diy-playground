"""Public victory-side relation estimates derived from identity beliefs."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Literal

from sgs.contracts.ids import PlayerId

from .identity import IdentityBelief

type RoleRelation = Literal["aligned", "opposed", "other"]


def standard_identity_relation(own_role: str, other_role: str) -> RoleRelation:
    """Standard four-role identity victory relationship, excluding temporary deals."""

    if own_role == "renegade":
        return "opposed"
    if other_role == "renegade":
        return "other"
    if own_role in {"lord", "loyalist"}:
        return "aligned" if other_role in {"lord", "loyalist"} else "opposed"
    if own_role == "rebel":
        return "aligned" if other_role == "rebel" else "opposed"
    return "aligned" if own_role == other_role else "other"


@dataclass(frozen=True, slots=True)
class RelationshipAssessment:
    """Descriptive relation probabilities for one target under current belief."""

    player: PlayerId
    aligned_probability: float
    opposed_probability: float
    other_probability: float
    role_probabilities: Mapping[str, float]
    most_likely_role: str

    @property
    def hostility_score(self) -> float:
        """Heuristic score in [-1, 1]; positive means likely victory-side opponent."""

        return self.opposed_probability - self.aligned_probability

    def to_dict(self) -> dict[str, object]:
        return {
            "player": int(self.player),
            "aligned_probability": self.aligned_probability,
            "opposed_probability": self.opposed_probability,
            "other_probability": self.other_probability,
            "role_probabilities": dict(self.role_probabilities),
            "most_likely_role": self.most_likely_role,
            "hostility_score": self.hostility_score,
        }


def assess_relationships(
    belief: IdentityBelief,
    *,
    observer_role: str | None = None,
    role_relation: Callable[[str, str], RoleRelation] = standard_identity_relation,
) -> dict[PlayerId, RelationshipAssessment]:
    """Aggregate role marginals into aligned/opposed/other relation probabilities."""

    own_marginal = belief.marginal(belief.observer)
    if observer_role is None:
        own_role = belief.most_likely_role(belief.observer)
    else:
        own_role = observer_role
        if observer_role not in own_marginal or own_marginal[observer_role] <= 0.0:
            raise ValueError("observer_role is impossible under the supplied identity belief")
    result: dict[PlayerId, RelationshipAssessment] = {}
    for player in belief.players:
        if player == belief.observer:
            continue
        marginals = belief.marginal(player)
        aligned = 0.0
        opposed = 0.0
        other = 0.0
        for role, probability in marginals.items():
            if probability <= 0.0:
                continue
            relation = role_relation(own_role, role)
            if relation == "aligned":
                aligned += probability
            elif relation == "opposed":
                opposed += probability
            else:
                other += probability
        result[player] = RelationshipAssessment(
            player=player,
            aligned_probability=aligned,
            opposed_probability=opposed,
            other_probability=other,
            role_probabilities=dict(marginals),
            most_likely_role=belief.most_likely_role(player),
        )
    return result


__all__ = [
    "RelationshipAssessment",
    "RoleRelation",
    "assess_relationships",
    "standard_identity_relation",
]
