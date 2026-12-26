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

from sgs.contracts.action import ActionView, SelectCardActionView, UseActiveActionView
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import Observation, PlayerView, VisibleCard

from .relations import RelationshipAssessment
from .response_planning import MAX_BRANCHES, MAX_PAYMENTS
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
class DefensiveAssistance:
    """Explain one optional payment on behalf of another defender."""

    beneficiary: PlayerId
    accepted: bool
    basis: str
    alignment: float
    threshold: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "beneficiary": int(self.beneficiary),
            "basis": self.basis,
            "alignment": self.alignment,
            "threshold": self.threshold,
        }


def draw_priority(count: int) -> int:
    """Existing baseline for a draw action. Charge its fixed component only once."""
    return 55 + count * 5


@dataclass(frozen=True, slots=True)
class ResourceEstimate:
    """Self-only outlook without predicting a rescue, not a settlement result."""

    health: int
    health_cost: int
    draws: int
    draw_credit: int
    loss_cost: int

    @property
    def score(self) -> int:
        return self.draw_credit - self.loss_cost

    def to_dict(self) -> dict[str, Any]:
        return {
            "health": self.health,
            "health_cost": self.health_cost,
            "draws_before_dying": self.draws,
            "reaches_dying": self.health_cost >= self.health,
            "draw_credit": self.draw_credit,
            "loss_cost": self.loss_cost,
            "resource_score": self.score,
        }


@dataclass(frozen=True, slots=True)
class PublicResourceModel:
    """Policy-side public response, retention and target-pressure estimates.

    ``version`` is part of the policy version and experiment manifest. The
    rescue/Nullify thresholds compare estimated aligned versus opposed
    probabilities; they never alter legal action availability. The resource
    action weights value self-directed health and maximum-health costs from
    stable typed action semantics rather than skill names or localized labels.
    """

    version: str = "6"
    rescue_hostility_threshold: float = 0.10
    nullify_hostility_threshold: float = 0.10
    target_pressure_weight: float = 3.0
    health_loss_weight: float = 50.0
    lethal_health_loss_weight: float = 100.0
    exposed_health_loss_weight: float = 35.0
    max_health_loss_weight: float = 60.0
    critical_max_health_loss_weight: float = 60.0
    max_health_gain_weight: float = 70.0
    plan_consecutive_responses: bool = True
    plan_defensive_assistance: bool = True
    plan_active_resources: bool = True
    avoid_funding_self_attack: bool = True

    def __post_init__(self) -> None:
        if type(self.avoid_funding_self_attack) is not bool:
            raise TypeError("avoid_funding_self_attack must be a bool")
        if not isinstance(self.plan_consecutive_responses, bool):
            raise TypeError("plan_consecutive_responses must be a bool")
        if not isinstance(self.plan_active_resources, bool):
            raise TypeError("plan_active_resources must be a bool")
        if not isinstance(self.plan_defensive_assistance, bool):
            raise TypeError("plan_defensive_assistance must be a bool")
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
        for label, value in (
            ("health_loss_weight", self.health_loss_weight),
            ("lethal_health_loss_weight", self.lethal_health_loss_weight),
            ("exposed_health_loss_weight", self.exposed_health_loss_weight),
            ("max_health_loss_weight", self.max_health_loss_weight),
            ("critical_max_health_loss_weight", self.critical_max_health_loss_weight),
            ("max_health_gain_weight", self.max_health_gain_weight),
        ):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{label} must be numeric")
            if not 0.0 <= float(value) <= 500.0:
                raise ValueError(f"{label} must be within [0, 500]")

    @property
    def source(self) -> str:
        return f"sgs.public-resources@{self.version}#{strategy_config_digest(self.manifest())}"

    def manifest(self) -> dict[str, Any]:
        return {
            "model_id": "sgs.public-resources",
            "version": self.version,
            "plan_consecutive_responses": self.plan_consecutive_responses,
            "plan_defensive_assistance": self.plan_defensive_assistance,
            "plan_active_resources": self.plan_active_resources,
            "avoid_funding_self_attack": self.avoid_funding_self_attack,
            "response_plan_max_payments": MAX_PAYMENTS,
            "response_plan_max_branches": MAX_BRANCHES,
            "rescue_hostility_threshold": float(self.rescue_hostility_threshold),
            "nullify_hostility_threshold": float(self.nullify_hostility_threshold),
            "target_pressure_weight": float(self.target_pressure_weight),
            "health_loss_weight": float(self.health_loss_weight),
            "lethal_health_loss_weight": float(self.lethal_health_loss_weight),
            "exposed_health_loss_weight": float(self.exposed_health_loss_weight),
            "max_health_loss_weight": float(self.max_health_loss_weight),
            "critical_max_health_loss_weight": float(self.critical_max_health_loss_weight),
            "max_health_gain_weight": float(self.max_health_gain_weight),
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

    def _loss_cost(self, health: int, amount: int) -> int:
        remaining = health - amount
        cost = self.health_loss_weight * amount
        if remaining <= 0:
            cost += self.lethal_health_loss_weight
        elif remaining == 1:
            cost += self.exposed_health_loss_weight
        return round(cost)

    def active_resources(
        self, observation: Observation, action: UseActiveActionView
    ) -> ResourceEstimate | None:
        """Price the visible prefix only. No hidden rescue or card-face forecast."""
        if (
            not self.plan_active_resources
            or not action.steps
            or action.player != observation.observer
        ):
            return None
        owner = _view(observation, observation.observer)
        if owner is None or not owner.alive or owner.health <= 0:
            return None
        loss = draws = 0
        for step in action.steps:
            if step.kind == "draw_cards":
                draws += step.amount
            elif step.kind == "lose_health":
                loss += step.amount
                if loss >= owner.health:
                    break
            else:
                return None
        return ResourceEstimate(
            owner.health,
            loss,
            draws,
            draw_priority(draws) if draws else 0,
            self._loss_cost(owner.health, loss) if loss else 0,
        )

    def self_resource_action_score(self, observation: Observation, action: ActionView) -> int:
        """Value generic self-only health/max-health actions from public state.

        ``lose_health`` loses recoverable current health, which becomes riskier
        near zero; negative ``change_max_health`` permanently reduces capacity
        and becomes more costly near the last maximum-health point. Positive
        maximum-health changes are beneficial. Actions targeting another role
        are neutral here because this public resource model has no identity
        relationship input; identity-aware policies may add target valuation.
        """

        raw_target = action.get("target")
        if (
            action.kind not in {"lose_health", "change_max_health"}
            or isinstance(raw_target, bool)
            or not isinstance(raw_target, int)
            or raw_target != int(observation.observer)
        ):
            return 0
        owner = _view(observation, observation.observer)
        if owner is None or not owner.alive:
            return 0
        if action.kind == "lose_health":
            raw_amount = action.get("amount")
            if isinstance(raw_amount, bool) or not isinstance(raw_amount, int) or raw_amount <= 0:
                return 0
            return -self._loss_cost(owner.health, raw_amount)
        raw_delta = action.get("delta")
        if isinstance(raw_delta, bool) or not isinstance(raw_delta, int) or raw_delta == 0:
            return 0
        if raw_delta > 0:
            return round(self.max_health_gain_weight * raw_delta)
        points = -raw_delta
        remaining_max = owner.max_health - points
        cost = self.max_health_loss_weight * points
        if remaining_max <= 1:
            cost += self.critical_max_health_loss_weight
        return -round(cost)

    def defensive_assistance(
        self,
        observation: Observation,
        *,
        beneficiary: PlayerId | None,
        relationships: Mapping[PlayerId, RelationshipAssessment],
    ) -> DefensiveAssistance | None:
        """Decide whether to spend a card protecting another player's health.

        A renegade loses on a premature lord death, despite the lord being
        an eventual opponent. One remaining HP is a public warning, not an
        assertion that damage will be lethal or that rescue is unavailable.
        """

        if not self.plan_defensive_assistance or beneficiary in (None, observation.observer):
            return None
        relation = relationships.get(beneficiary)
        actor = _view(observation, observation.observer)
        target = _view(observation, beneficiary)
        if (
            relation is None
            or actor is None
            or target is None
            or not target.alive
            or not actor.alive
        ):
            return None
        # Finite sums over hundreds of worlds can overshoot a unit endpoint.
        alignment = max(-1.0, min(1.0, -relation.hostility_score))
        threshold = self.rescue_hostility_threshold
        if (
            actor.own_role == "renegade"
            and target.revealed_role == "lord"
            and target.health == 1
            and len(observation.alive) > 2
        ):
            return DefensiveAssistance(beneficiary, True, "preserve_lord", alignment, threshold)
        if abs(alignment) <= threshold:
            return None
        return DefensiveAssistance(
            beneficiary,
            alignment > 0,
            "aligned" if alignment > 0 else "opposed",
            alignment,
            threshold,
        )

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
    "DefensiveAssistance",
    "PublicResourceModel",
    "ResourceEstimate",
    "draw_priority",
]
