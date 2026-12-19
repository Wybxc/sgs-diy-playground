"""Versioned public resource heuristics for generic strategy programs.

These estimates read only legal ``Observation`` facts and typed action fields.
They are deliberately small, replaceable heuristics rather than objective card
values or rule facts. Skill authors can still override them with cognition
contributions or a recommended policy.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from sgs.contracts.action import SelectCardActionView
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import Observation, PlayerView, VisibleCard

from .relations import RelationshipAssessment
from .versioning import strategy_config_digest

HARMFUL_TRICKS = frozenset(
    {
        "决斗",
        "南蛮入侵",
        "万箭齐发",
        "过河拆桥",
        "顺手牵羊",
        "火攻",
        "乐不思蜀",
        "兵粮寸断",
        "闪电",
    }
)
BENEFICIAL_TRICKS = frozenset({"无中生有"})
TARGET_PRESSURE_CARDS = (
    frozenset(
        {
            "杀",
            "火杀",
            "雷杀",
            "决斗",
            "火攻",
            "借刀杀人",
        }
    )
    | HARMFUL_TRICKS
)
DEFENSIVE_CARDS = frozenset({"闪", "桃", "无懈可击"})


def _view(observation: Observation, player: PlayerId) -> PlayerView | None:
    return next((item for item in observation.players if item.id == player), None)


def _known_hand_weights(hand: tuple[VisibleCard, ...]) -> float:
    weights = {"闪": 0.55, "桃": 0.30, "无懈可击": 0.15}
    return min(1.0, sum(weights.get(card.name, 0.0) for card in hand))


@dataclass(frozen=True, slots=True)
class PublicResourceModel:
    """Policy-side public response, retention and target-pressure estimates.

    ``version`` is part of the policy version and experiment manifest. The
    rescue/Nullify thresholds compare estimated aligned versus opposed
    probabilities; they never alter legal action availability.
    """

    version: str = "1"
    rescue_hostility_threshold: float = 0.10
    nullify_hostility_threshold: float = 0.10
    target_pressure_weight: float = 3.0

    def __post_init__(self) -> None:
        if not isinstance(self.version, str) or not self.version.strip():
            raise ValueError("public resource model needs a non-empty version")
        for label, value in (
            ("rescue_hostility_threshold", self.rescue_hostility_threshold),
            ("nullify_hostility_threshold", self.nullify_hostility_threshold),
        ):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{label} must be numeric")
            if not 0.0 <= float(value) <= 1.0:
                raise ValueError(f"{label} must be within [0, 1]")
        if isinstance(self.target_pressure_weight, bool) or not isinstance(
            self.target_pressure_weight, (int, float)
        ):
            raise ValueError("target_pressure_weight must be numeric")
        if not 0.0 <= float(self.target_pressure_weight) <= 10.0:
            raise ValueError("target_pressure_weight must be within [0, 10]")

    @property
    def source(self) -> str:
        return f"sgs.public-resources@{self.version}#{strategy_config_digest(self.manifest())}"

    def manifest(self) -> dict[str, Any]:
        return {
            "model_id": "sgs.public-resources",
            "version": self.version,
            "rescue_hostility_threshold": float(self.rescue_hostility_threshold),
            "nullify_hostility_threshold": float(self.nullify_hostility_threshold),
            "target_pressure_weight": float(self.target_pressure_weight),
            "harmful_tricks": sorted(HARMFUL_TRICKS),
            "beneficial_tricks": sorted(BENEFICIAL_TRICKS),
            "target_pressure_cards": sorted(TARGET_PRESSURE_CARDS),
            "defensive_cards": sorted(DEFENSIVE_CARDS),
        }

    def response_capacity(self, observation: Observation, player: PlayerId) -> float:
        """Estimate visible defensive response capacity in [0, 1].

        For the observer's own hand, card faces are known and weighted. For
        other players only public hand counts are used; hidden identities are
        never inspected.
        """

        player_view = _view(observation, player)
        if player_view is None or not player_view.alive:
            return 0.0
        if player_view.hand is not None:
            return _known_hand_weights(player_view.hand)
        return min(1.0, max(0, player_view.hand_count) * 0.25)

    @staticmethod
    def target_pressure_applies(card_name: str) -> bool:
        """Only attack/hostile card uses treat lower response capacity as pressure."""

        return card_name in TARGET_PRESSURE_CARDS

    def target_pressure_bonus(self, observation: Observation, target: PlayerId) -> int:
        """Prefer publicly easier-to-pressure targets with fewer response cards."""

        player_view = _view(observation, target)
        if player_view is None or not player_view.alive:
            return 0
        capacity = self.response_capacity(observation, target)
        return round(self.target_pressure_weight * (1.0 - capacity))

    def retention_bonus(
        self,
        observation: Observation,
        owner: PlayerId,
        action: SelectCardActionView,
    ) -> int:
        """Extra keep-value for visible defensive cards during discard/select."""

        if action.visibility != "own":
            return 0
        if action.intent not in {"discard", "select"} or action.zone not in {"hand", "equipment"}:
            return 0
        if action.card is None or action.card.name not in DEFENSIVE_CARDS:
            return 0
        owner_view = _view(observation, owner)
        if owner_view is None or not owner_view.alive:
            return 0
        missing = max(0, owner_view.max_health - owner_view.health)
        name = action.card.name
        if name == "桃":
            return 6 + min(8, missing * 2)
        if name == "闪":
            return 8 + min(4, missing)
        # The generic baseline otherwise undervalues 无懈可击 relative to 杀.
        return 28

    def rescue_decision(
        self,
        *,
        observer: PlayerId,
        beneficiary: PlayerId,
        relationships: Mapping[PlayerId, RelationshipAssessment],
    ) -> bool | None:
        """Return a rescue accept/decline preference when public relations decide it."""

        if beneficiary == observer:
            return None
        relation = relationships.get(beneficiary)
        if relation is None:
            return None
        if relation.hostility_score > self.rescue_hostility_threshold:
            return False
        if relation.hostility_score < -self.rescue_hostility_threshold:
            return True
        return None

    def nullify_decision(
        self,
        *,
        observer: PlayerId,
        beneficiary: PlayerId | None,
        pending_card_name: str | None,
        relationships: Mapping[PlayerId, RelationshipAssessment],
    ) -> bool | None:
        """Use public original-card polarity and target relations for one Nullify.

        Returns ``None`` when the public context is insufficient; callers keep
        their baseline behavior or an authored response contribution instead.
        """

        if beneficiary is None or pending_card_name is None:
            return None
        harmful = pending_card_name in HARMFUL_TRICKS
        beneficial = pending_card_name in BENEFICIAL_TRICKS
        if not harmful and not beneficial:
            return None
        if beneficiary == observer:
            return harmful
        relation = relationships.get(beneficiary)
        if relation is None:
            return None
        if harmful:
            if relation.hostility_score < -self.nullify_hostility_threshold:
                return True
            if relation.hostility_score > self.nullify_hostility_threshold:
                return False
            return None
        if relation.hostility_score > self.nullify_hostility_threshold:
            return True
        if relation.hostility_score < -self.nullify_hostility_threshold:
            return False
        return None


DEFAULT_PUBLIC_RESOURCE_MODEL = PublicResourceModel()


__all__ = [
    "BENEFICIAL_TRICKS",
    "DEFAULT_PUBLIC_RESOURCE_MODEL",
    "DEFENSIVE_CARDS",
    "HARMFUL_TRICKS",
    "TARGET_PRESSURE_CARDS",
    "PublicResourceModel",
]
