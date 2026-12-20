"""Versioned public threat, exposure and relation-aware targeting heuristics.

These estimates read only legal ``Observation`` fields and typed action data.
They are policy-side heuristics, not objective card values or rule facts.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from sgs.contracts.action import SelectCardActionView
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import Observation, PlayerView

from .relations import RelationshipAssessment
from .valuation import BENEFICIAL_TRICKS, DEFENSIVE_CARDS, TARGET_PRESSURE_CARDS
from .versioning import strategy_config_digest

HOSTILE_TARGET_CARDS = TARGET_PRESSURE_CARDS - {"借刀杀人"}
BENEFICIAL_TARGET_CARDS = BENEFICIAL_TRICKS | {"桃", "桃园结义", "五谷丰登"}

type TargetRelationDirection = Literal["hostile", "beneficial", "neutral"]


def target_relation_direction(card_name: str) -> int:
    """Return +1 for hostile targets, -1 for beneficial targets, else 0.

    The mapping is intentionally small and replaceable. Unknown DIY cards are
    neutral rather than guessed from localized labels.
    """

    if card_name in HOSTILE_TARGET_CARDS:
        return 1
    if card_name in BENEFICIAL_TARGET_CARDS:
        return -1
    return 0


def _view(observation: Observation, player: PlayerId) -> PlayerView | None:
    return next((item for item in observation.players if item.id == player), None)


@dataclass(frozen=True, slots=True)
class PublicThreatModel:
    """Public capability pressure, personal exposure and relation-aware targeting.

    ``version`` and weights enter policy versions and experiment manifests.
    Hostile pressure uses only public health, hand counts and visible equipment;
    private hand faces and hidden roles are never available to this model.
    """

    version: str = "2"
    threat_target_weight: float = 0.5
    survival_retention_weight: float = 30.0
    pressure_floor_weight: float = 0.8

    def __post_init__(self) -> None:
        if not isinstance(self.version, str) or not self.version.strip():
            raise ValueError("public threat model needs a non-empty version")
        if isinstance(self.threat_target_weight, bool) or not isinstance(
            self.threat_target_weight, (int, float)
        ):
            raise ValueError("threat_target_weight must be numeric")
        if not 0.0 <= float(self.threat_target_weight) <= 5.0:
            raise ValueError("threat_target_weight must be within [0, 5]")
        if isinstance(self.survival_retention_weight, bool) or not isinstance(
            self.survival_retention_weight, (int, float)
        ):
            raise ValueError("survival_retention_weight must be numeric")
        if not 0.0 <= float(self.survival_retention_weight) <= 100.0:
            raise ValueError("survival_retention_weight must be within [0, 100]")
        if isinstance(self.pressure_floor_weight, bool) or not isinstance(
            self.pressure_floor_weight, (int, float)
        ):
            raise ValueError("pressure_floor_weight must be numeric")
        if not 0.0 <= float(self.pressure_floor_weight) <= 1.0:
            raise ValueError("pressure_floor_weight must be within [0, 1]")

    @property
    def source(self) -> str:
        return f"sgs.public-threat@{self.version}#{strategy_config_digest(self.manifest())}"

    def manifest(self) -> dict[str, Any]:
        return {
            "model_id": "sgs.public-threat",
            "version": self.version,
            "threat_target_weight": float(self.threat_target_weight),
            "survival_retention_weight": float(self.survival_retention_weight),
            "pressure_floor_weight": float(self.pressure_floor_weight),
            "hostile_target_cards": sorted(HOSTILE_TARGET_CARDS),
            "beneficial_target_cards": sorted(BENEFICIAL_TARGET_CARDS),
        }

    def offensive_pressure(self, observation: Observation, player: PlayerId) -> float:
        """Estimate public capability in [0, 1] from health, hand count and equipment."""

        view = _view(observation, player)
        if view is None or not view.alive:
            return 0.0
        max_health = max(1, view.max_health)
        health_ratio = min(1.0, max(0.0, view.health / max_health))
        hand_ratio = min(1.0, max(0, view.hand_count) / 4.0)
        equipment_ratio = min(1.0, len(view.equipment) / 2.0)
        return 0.45 * health_ratio + 0.35 * hand_ratio + 0.20 * equipment_ratio

    def exposure(self, observation: Observation, player: PlayerId) -> float:
        """Estimate relationship-free personal vulnerability in [0, 1]."""

        view = _view(observation, player)
        if view is None or not view.alive:
            return 0.0
        max_health = max(1, view.max_health)
        missing_health = min(1.0, max(0.0, (max_health - view.health) / max_health))
        hand_drought = 1.0 - min(1.0, max(0, view.hand_count) / 3.0)
        return round(0.65 * missing_health + 0.35 * hand_drought, 6)

    def survival_risk(
        self,
        observation: Observation,
        observer: PlayerId,
        relationships: Mapping[PlayerId, RelationshipAssessment] | None = None,
    ) -> float:
        """Combine personal exposure with known hostile public pressure in [0, 1].

        Intrinsic exposure is zero for a healthy character with enough hand
        cards, but hostile public pressure must still contribute to the
        retention estimate. The external-pressure floor prevents that zero
        from masking an armed or otherwise threatening opposing side.
        """

        base = self.exposure(observation, observer)
        if not relationships:
            return base
        hostile_pressure = 0.0
        for view in observation.players:
            if view.id == observer or not view.alive:
                continue
            relation = relationships.get(view.id)
            if relation is None or relation.hostility_score <= 0.0:
                continue
            hostile_pressure += relation.hostility_score * self.offensive_pressure(
                observation,
                view.id,
            )
        bounded_pressure = min(1.0, hostile_pressure / 2.0)
        intrinsic = base * (1.0 + bounded_pressure)
        external_floor = self.pressure_floor_weight * bounded_pressure
        return round(min(1.0, max(intrinsic, external_floor)), 6)

    def defensive_retention_bonus(
        self,
        observation: Observation,
        owner: PlayerId,
        action: SelectCardActionView,
        relationships: Mapping[PlayerId, RelationshipAssessment],
    ) -> int:
        """Increase keep-value for own defensive cards when public risk is high."""

        if owner != observation.observer or action.visibility != "own":
            return 0
        if action.intent not in {"discard", "select"} or action.zone not in {"hand", "equipment"}:
            return 0
        if action.card is None or action.card.name not in DEFENSIVE_CARDS:
            return 0
        risk = self.survival_risk(observation, owner, relationships)
        if risk <= 0.0:
            return 0
        return round(self.survival_retention_weight * risk)


def identity_target_relation_score(
    *,
    observation: Observation,
    actor: PlayerId,
    targets: tuple[int, ...],
    card_name: str,
    relationships: Mapping[PlayerId, RelationshipAssessment],
    threat_model: PublicThreatModel | None = None,
) -> float:
    """Score target desirability with correct hostile/beneficial polarity.

    Positive means the action's relation-aware target preference is favorable.
    Neutral/unknown card names return zero instead of treating every target as
    an enemy. Desirable relation matches are scaled by the target's public
    offensive pressure when a threat model is supplied: stronger enemies are
    preferred for hostile cards and stronger allies for beneficial cards.
    """

    direction = target_relation_direction(card_name)
    if direction == 0 or not relationships:
        return 0.0
    score = 0.0
    for raw_target in targets:
        target = PlayerId(raw_target)
        if target == actor:
            continue
        relation = relationships.get(target)
        if relation is None:
            continue
        preference = direction * relation.hostility_score
        if preference == 0.0:
            continue
        if threat_model is not None:
            preference *= 1.0 + (
                threat_model.threat_target_weight
                * threat_model.offensive_pressure(observation, target)
            )
        score += preference
    return score


DEFAULT_PUBLIC_THREAT_MODEL = PublicThreatModel()


__all__ = [
    "BENEFICIAL_TARGET_CARDS",
    "DEFAULT_PUBLIC_THREAT_MODEL",
    "HOSTILE_TARGET_CARDS",
    "PublicThreatModel",
    "TargetRelationDirection",
    "identity_target_relation_score",
    "target_relation_direction",
]
