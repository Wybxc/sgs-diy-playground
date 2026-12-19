"""Public behavioral likelihood models for heuristic identity beliefs.

These are policy-side, versioned estimates supplied by strategy configuration.
They consume only neutral public event headers from a legal ``Observation``;
they do not inspect engine state, hidden roles, private hands, or trace payloads.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Literal

from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import Observation, PublicEvent

from .identity import IdentityEvidence
from .versioning import strategy_config_digest


@dataclass(frozen=True, slots=True)
class PublicBehaviorModel:
    """Map one public behavior event to calibrated role likelihood evidence.

    ``role_rates`` are configurable P(observed behavior | role) estimates and
    ``peer_baseline`` is the same-class comparator passed to
    :meth:`IdentityEvidence.calibrated`. They are heuristic model parameters,
    not objective probabilities or rule facts.
    """

    model_id: str
    version: str
    event_kinds: frozenset[str]
    role_rates: Mapping[str, float]
    peer_baseline: float
    smoothing: float = 1e-3
    target: Literal["public_lord"] = "public_lord"

    def __post_init__(self) -> None:
        for label, value in (("model_id", self.model_id), ("version", self.version)):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"public behavior model needs a non-empty {label}")
        if not isinstance(self.event_kinds, frozenset) or not self.event_kinds:
            raise ValueError("public behavior model needs non-empty event_kinds")
        if any(not isinstance(kind, str) or not kind.strip() for kind in self.event_kinds):
            raise ValueError("public behavior event kinds must be non-empty strings")
        if not isinstance(self.role_rates, Mapping) or not self.role_rates:
            raise ValueError("public behavior model needs non-empty role_rates")
        if self.target != "public_lord":
            raise ValueError("public behavior model target must be 'public_lord'")
        # Construction reuses the calibration validation so malformed rates,
        # baseline, or smoothing cannot fail only at a later decision.
        IdentityEvidence.calibrated(
            evidence_id="validation",
            source=self.source,
            actor=PlayerId(1),
            role_rates=self.role_rates,
            peer_baseline=self.peer_baseline,
            smoothing=self.smoothing,
        )
        object.__setattr__(
            self,
            "role_rates",
            MappingProxyType(dict(self.role_rates)),
        )

    @property
    def source(self) -> str:
        return f"{self.model_id}@{self.version}#{strategy_config_digest(self.manifest())}"

    def manifest(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "version": self.version,
            "event_kinds": sorted(self.event_kinds),
            "role_rates": {role: float(rate) for role, rate in sorted(self.role_rates.items())},
            "peer_baseline": float(self.peer_baseline),
            "smoothing": float(self.smoothing),
            "target": self.target,
        }

    def evidence_for(
        self,
        observation: Observation,
        event: PublicEvent,
    ) -> IdentityEvidence | None:
        """Derive evidence only when the modeled public condition is satisfied."""

        if event.kind not in self.event_kinds or event.actor is None:
            return None
        if event.actor == observation.observer:
            return None
        seated = {view.id: view for view in observation.players}
        actor_view = seated.get(event.actor)
        if actor_view is None or not actor_view.alive:
            return None
        lord = next(
            (
                view.id
                for view in observation.players
                if view.revealed_role == "lord" and view.alive
            ),
            None,
        )
        if lord is None or event.actor == lord or event.targets != (lord,):
            return None
        return IdentityEvidence.calibrated(
            evidence_id=f"{self.model_id}:event:{event.sequence}",
            source=self.source,
            actor=event.actor,
            role_rates=self.role_rates,
            peer_baseline=self.peer_baseline,
            smoothing=self.smoothing,
            public_event_sequence=event.sequence,
        )


PUBLIC_LORD_HOSTILITY_MODEL = PublicBehaviorModel(
    model_id="sgs.public-behavior.opposes-lord",
    version="1",
    event_kinds=frozenset({"damage.after", "damage.prevented", "death"}),
    role_rates={"lord": 0.08, "loyalist": 0.12, "rebel": 0.68, "renegade": 0.32},
    peer_baseline=0.30,
)

PUBLIC_LORD_SUPPORT_MODEL = PublicBehaviorModel(
    model_id="sgs.public-behavior.supports-lord",
    version="1",
    event_kinds=frozenset({"healed"}),
    role_rates={"lord": 0.02, "loyalist": 0.68, "rebel": 0.10, "renegade": 0.28},
    peer_baseline=0.30,
)

DEFAULT_PUBLIC_BEHAVIOR_MODELS: tuple[PublicBehaviorModel, ...] = (
    PUBLIC_LORD_HOSTILITY_MODEL,
    PUBLIC_LORD_SUPPORT_MODEL,
)


__all__ = [
    "DEFAULT_PUBLIC_BEHAVIOR_MODELS",
    "PUBLIC_LORD_HOSTILITY_MODEL",
    "PUBLIC_LORD_SUPPORT_MODEL",
    "PublicBehaviorModel",
]
