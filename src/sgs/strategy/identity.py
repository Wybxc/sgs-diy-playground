"""Exact joint identity beliefs over legal role assignments.

The belief state enumerates complete role worlds consistent with the observer's
own role, publicly revealed roles and fixed role counts. It consumes only legal
``Observation`` fields; behavioral evidence is an explicit caller-supplied
likelihood update with public provenance, never hidden state.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import Observation

STANDARD_EIGHT_PLAYER_ROLES: Mapping[str, int] = MappingProxyType(
    {
        "lord": 1,
        "loyalist": 2,
        "rebel": 4,
        "renegade": 1,
    }
)


def _validate_probability(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a finite number")
    number = float(value)
    if not math.isfinite(number) or not 0.0 <= number <= 1.0:
        raise ValueError(f"{label} must be within [0, 1]")
    return number


@dataclass(frozen=True, slots=True)
class IdentityEvidence:
    """Public behavioral likelihood evidence for one actor's role.

    ``role_likelihoods`` are positive relative likelihoods; scaling every role
    by the same constant leaves the posterior unchanged. ``calibrated`` emits
    likelihood ratios against an explicit peer baseline, so their expectation
    under the prior can exceed one.
    """

    evidence_id: str
    source: str
    actor: PlayerId
    role_likelihoods: tuple[tuple[str, float], ...]
    public_decision_id: int | None = None
    public_event_sequence: int | None = None
    reason: str = ""

    def __post_init__(self) -> None:
        for label, value in (
            ("evidence_id", self.evidence_id),
            ("source", self.source),
        ):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"identity evidence needs a non-empty {label}")
        roles: list[str] = []
        for pair in self.role_likelihoods:
            if not isinstance(pair, tuple) or len(pair) != 2:
                raise ValueError("role_likelihoods must be (role, likelihood) tuples")
            role, raw = pair
            if not isinstance(role, str) or not role.strip():
                raise ValueError("identity evidence role must be a non-empty string")
            if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                raise ValueError("identity likelihood must be numeric")
            number = float(raw)
            if not math.isfinite(number) or number <= 0.0:
                raise ValueError("identity likelihood must be finite and positive")
            roles.append(role)
        if not roles:
            raise ValueError("identity evidence needs at least one role likelihood")
        if len(set(roles)) != len(roles):
            raise ValueError("identity evidence contains duplicate roles")
        for label, value in (
            ("public_decision_id", self.public_decision_id),
            ("public_event_sequence", self.public_event_sequence),
        ):
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, int) or value <= 0
            ):
                raise ValueError(f"{label} must be a positive integer or None")
        if not isinstance(self.reason, str):
            raise ValueError("identity evidence reason must be a string")

    @property
    def likelihoods(self) -> dict[str, float]:
        return dict(self.role_likelihoods)

    @classmethod
    def calibrated(
        cls,
        *,
        evidence_id: str,
        source: str,
        actor: PlayerId,
        role_rates: Mapping[str, float],
        peer_baseline: float,
        smoothing: float = 1e-3,
        public_decision_id: int | None = None,
        public_event_sequence: int | None = None,
        reason: str = "",
    ) -> IdentityEvidence:
        """Convert P(signal | role) and a same-class peer baseline into likelihoods.

        Rates are smoothed before taking the ratio to the peer baseline, which
        keeps rare or zero empirical cells finite and exposes the calibration
        assumption explicitly instead of claiming objective role probabilities.
        """

        if not role_rates:
            raise ValueError("calibrated evidence needs role_rates")
        if isinstance(smoothing, bool) or not isinstance(smoothing, (int, float)):
            raise ValueError("calibration smoothing must be non-negative")
        smoothing_value = float(smoothing)
        if not math.isfinite(smoothing_value) or smoothing_value < 0.0:
            raise ValueError("calibration smoothing must be finite and non-negative")
        baseline = _validate_probability(peer_baseline, "peer_baseline")

        def adjusted(rate: float) -> float:
            return (rate + smoothing_value) / (1.0 + 2.0 * smoothing_value)

        denominator = adjusted(baseline)
        if denominator <= 0.0:
            raise ValueError("peer baseline is zero without smoothing")
        likelihoods: list[tuple[str, float]] = []
        for role, raw_rate in sorted(role_rates.items()):
            if not isinstance(role, str) or not role.strip():
                raise ValueError("role_rates keys must be non-empty role strings")
            rate = _validate_probability(raw_rate, f"role rate for {role}")
            likelihoods.append((role, adjusted(rate) / denominator))
        return cls(
            evidence_id=evidence_id,
            source=source,
            actor=actor,
            role_likelihoods=tuple(likelihoods),
            public_decision_id=public_decision_id,
            public_event_sequence=public_event_sequence,
            reason=reason,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "evidence_id": self.evidence_id,
            "source": self.source,
            "actor": int(self.actor),
            "role_likelihoods": {role: likelihood for role, likelihood in self.role_likelihoods},
            "public_decision_id": self.public_decision_id,
            "public_event_sequence": self.public_event_sequence,
            "reason": self.reason,
        }


@dataclass(frozen=True, slots=True)
class AppliedIdentityEvidence:
    evidence: IdentityEvidence
    predictive_likelihood_ratio: float

    def to_dict(self) -> dict[str, Any]:
        return {
            **self.evidence.to_dict(),
            "predictive_likelihood_ratio": self.predictive_likelihood_ratio,
        }


def _multiset_roles(
    remaining: tuple[tuple[str, int], ...],
) -> Iterator[tuple[str, ...]]:
    if not remaining:
        yield ()
        return
    for index, (role, count) in enumerate(remaining):
        if count <= 0:
            continue
        next_counts = list(remaining)
        rest: list[tuple[str, int]] = []
        if count > 1:
            next_counts[index] = (role, count - 1)
            rest = next_counts
        else:
            rest = next_counts[:index] + next_counts[index + 1 :]
        for tail in _multiset_roles(tuple(rest)):
            yield (role, *tail)


@dataclass(frozen=True, slots=True)
class IdentityBelief:
    """Exact weighted joint distribution over complete legal role assignments."""

    observer: PlayerId
    players: tuple[PlayerId, ...]
    role_counts: tuple[tuple[str, int], ...]
    worlds: tuple[tuple[str, ...], ...]
    weights: tuple[float, ...]
    evidence: tuple[AppliedIdentityEvidence, ...] = ()

    def __post_init__(self) -> None:
        if not self.players or len(set(self.players)) != len(self.players):
            raise ValueError("identity belief needs distinct seated players")
        if self.observer not in self.players:
            raise ValueError("identity belief observer must be seated")
        if not self.worlds or len(self.worlds) != len(self.weights):
            raise ValueError("identity belief needs one positive weight per world")
        role_names = tuple(role for role, _ in self.role_counts)
        if len(set(role_names)) != len(role_names):
            raise ValueError("identity belief role counts contain duplicates")
        total = 0.0
        positive_counts = {role: count for role, count in self.role_counts if count > 0}
        for world, weight in zip(self.worlds, self.weights, strict=True):
            if len(world) != len(self.players):
                raise ValueError("identity world length does not match players")
            if any(role not in role_names for role in world):
                raise ValueError("identity world contains an undeclared role")
            if dict(Counter(world)) != positive_counts:
                raise ValueError("identity world violates declared role counts")
            if not math.isfinite(weight) or weight < 0.0:
                raise ValueError("identity weights must be finite and non-negative")
            total += weight
        if abs(total - 1.0) > 1e-9:
            raise ValueError("identity world weights must sum to one")

    @property
    def possible_roles(self) -> tuple[str, ...]:
        return tuple(role for role, _ in self.role_counts)

    @property
    def world_count(self) -> int:
        return len(self.worlds)

    @classmethod
    def from_observation(
        cls,
        observation: Observation,
        *,
        role_counts: Mapping[str, int] | None = None,
    ) -> IdentityBelief | None:
        """Build uniform exact belief, or ``None`` when no legal identity info exists."""

        counts_map = dict(STANDARD_EIGHT_PLAYER_ROLES if role_counts is None else role_counts)
        if not counts_map:
            raise ValueError("identity role_counts cannot be empty")
        for role, count in counts_map.items():
            if not isinstance(role, str) or not role.strip():
                raise ValueError("identity role names must be non-empty strings")
            if isinstance(count, bool) or not isinstance(count, int) or count < 0:
                raise ValueError("identity role counts must be non-negative integers")
        players = tuple(view.id for view in observation.players)
        if len(players) != len(set(players)):
            raise ValueError("observation contains duplicate player ids")
        if sum(counts_map.values()) != len(players):
            if role_counts is None:
                return None
            raise ValueError("role counts must equal the number of seated players")

        by_id = {view.id: view for view in observation.players}
        observer_view = by_id.get(observation.observer)
        if observer_view is None or observer_view.own_role is None:
            return None
        fixed: dict[PlayerId, str] = {}
        for view in observation.players:
            roles: list[str] = []
            if view.own_role is not None:
                roles.append(view.own_role)
            if view.revealed_role is not None:
                roles.append(view.revealed_role)
            if len(set(roles)) > 1:
                raise ValueError(f"player {view.id} has conflicting private and public roles")
            if roles:
                role = roles[0]
                if role not in counts_map:
                    raise ValueError(f"observation contains undeclared role {role!r}")
                fixed[view.id] = role
        remaining = Counter(counts_map)
        for role in fixed.values():
            remaining[role] -= 1
            if remaining[role] < 0:
                raise ValueError("observed roles exceed the declared role counts")
        unknown = tuple(player for player in players if player not in fixed)
        remaining_items = tuple(
            (role, remaining[role]) for role in sorted(counts_map) if remaining[role]
        )
        worlds: list[tuple[str, ...]] = []
        if unknown:
            for assignment in _multiset_roles(remaining_items):
                assigned = dict(zip(unknown, assignment, strict=True))
                assigned.update(fixed)
                worlds.append(tuple(assigned[player] for player in players))
        else:
            worlds.append(tuple(fixed[player] for player in players))
        if not worlds:
            return None
        weight = 1.0 / len(worlds)
        return cls(
            observer=observation.observer,
            players=players,
            role_counts=tuple((role, counts_map[role]) for role in sorted(counts_map)),
            worlds=tuple(worlds),
            weights=tuple(weight for _ in worlds),
        )

    def _player_index(self, player: PlayerId) -> int:
        try:
            return self.players.index(player)
        except ValueError as error:
            raise ValueError(f"unknown belief player {player!r}") from error

    def probability(self, player: PlayerId, role: str) -> float:
        if role not in self.possible_roles:
            raise ValueError(f"unknown role {role!r}")
        index = self._player_index(player)
        return sum(
            weight
            for world, weight in zip(self.worlds, self.weights, strict=True)
            if world[index] == role
        )

    def marginal(self, player: PlayerId) -> dict[str, float]:
        index = self._player_index(player)
        totals = {role: 0.0 for role in self.possible_roles}
        for world, weight in zip(self.worlds, self.weights, strict=True):
            totals[world[index]] += weight
        return totals

    def marginals(self) -> dict[PlayerId, dict[str, float]]:
        return {player: self.marginal(player) for player in self.players}

    def most_likely_role(self, player: PlayerId) -> str:
        probabilities = self.marginal(player)
        order = {role: index for index, role in enumerate(self.possible_roles)}
        return min(
            probabilities,
            key=lambda role: (-probabilities[role], order[role]),
        )

    def joint_probability(self, assignments: Mapping[PlayerId, str]) -> float:
        if not assignments:
            return 1.0
        conditions: list[tuple[int, str]] = []
        for player, role in assignments.items():
            if role not in self.possible_roles:
                raise ValueError(f"unknown role {role!r}")
            conditions.append((self._player_index(player), role))
        return sum(
            weight
            for world, weight in zip(self.worlds, self.weights, strict=True)
            if all(world[index] == role for index, role in conditions)
        )

    def entropy(self) -> float:
        return -sum(weight * math.log(weight) for weight in self.weights if weight > 0.0)

    def update(self, evidence: IdentityEvidence) -> IdentityBelief:
        """Bayesian update over complete worlds using public behavioral likelihoods."""

        if not isinstance(evidence, IdentityEvidence):
            raise TypeError("identity belief update needs IdentityEvidence")
        index = self._player_index(evidence.actor)
        likelihoods = evidence.likelihoods
        for role in self.possible_roles:
            if role not in likelihoods:
                raise ValueError(f"behavior evidence must provide a likelihood for role {role!r}")
        weighted = [
            weight * likelihoods[world[index]]
            for world, weight in zip(self.worlds, self.weights, strict=True)
        ]
        total = sum(weighted)
        if not math.isfinite(total) or total <= 0.0:
            raise ValueError("behavior evidence leaves no positive identity probability mass")
        normalized = tuple(weight / total for weight in weighted)
        return IdentityBelief(
            observer=self.observer,
            players=self.players,
            role_counts=self.role_counts,
            worlds=self.worlds,
            weights=normalized,
            evidence=(
                *self.evidence,
                AppliedIdentityEvidence(evidence, total),
            ),
        )

    def summary(self) -> dict[str, Any]:
        return {
            "observer": int(self.observer),
            "world_count": self.world_count,
            "entropy": self.entropy(),
            "max_entropy": math.log(self.world_count),
            "marginals": {
                str(int(player)): probabilities
                for player, probabilities in self.marginals().items()
            },
            "evidence": [item.to_dict() for item in self.evidence],
        }


__all__ = [
    "STANDARD_EIGHT_PLAYER_ROLES",
    "AppliedIdentityEvidence",
    "IdentityBelief",
    "IdentityEvidence",
]
