"""Composable, observation-only cognition for strategy programs.

Content authors publish small cognitive contributions keyed by stable public
``SkillId`` values. Policies query estimates only through a ``CognitionContext``
wrapping the legal ``Observation`` and ``DecisionContext`` they already own.
Estimates are versioned heuristics with provenance; they are not rule facts,
objective card values or hidden-state projections.
"""

from __future__ import annotations

import hashlib
import math
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

from sgs.contracts.action import ActionView, ResponseProgress
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.observation import (
    DecisionContext,
    Observation,
    PlayerView,
    PublicEvent,
)

from .identity import IdentityEvidence


@dataclass(frozen=True, slots=True)
class CognitionContext:
    """Legal observation/context view passed to every cognitive contribution."""

    observation: Observation
    decision: DecisionContext

    def player(self, player: PlayerId) -> PlayerView | None:
        return next(
            (view for view in self.observation.players if view.id == player),
            None,
        )

    def visible_skills(self, player: PlayerId) -> frozenset[SkillId]:
        view = self.player(player)
        if view is None:
            return frozenset()
        return frozenset(SkillId(skill) for skill in view.skills)

    def has_visible_skill(self, player: PlayerId, skill: SkillId | str) -> bool:
        return SkillId(skill) in self.visible_skills(player)

    def public_general_id(self, player: PlayerId) -> str | None:
        view = self.player(player)
        return None if view is None else view.general_id

    def has_general(self, player: PlayerId, general_id: str) -> bool:
        """Match a public stable ``GeneralDef.id``, never a localized name."""

        return self.public_general_id(player) == general_id

    def living_players(self) -> tuple[PlayerView, ...]:
        return tuple(view for view in self.observation.players if view.alive)


@dataclass(frozen=True, slots=True)
class CardValueQuery:
    """Estimate contextual value of a card name/action material."""

    owner: PlayerId
    name: str
    operation: str
    zone: str | None = None
    source_skill: str | None = None

    def involved_players(self) -> tuple[PlayerId, ...]:
        return (self.owner,)


@dataclass(frozen=True, slots=True)
class ActionValueQuery:
    """Estimate contextual priority of one complete typed action/offer."""

    actor: PlayerId
    action: ActionView

    def involved_players(self) -> tuple[PlayerId, ...]:
        return (self.actor,)


@dataclass(frozen=True, slots=True)
class TargetValueQuery:
    """Estimate net priority of choosing a target with this structured action."""

    actor: PlayerId
    target: PlayerId
    action: ActionView

    def involved_players(self) -> tuple[PlayerId, ...]:
        return tuple(dict.fromkeys((self.actor, self.target)))


@dataclass(frozen=True, slots=True)
class TargetResponseQuery:
    """Estimate a target's defensive response risk for one proposed card use.

    The score is a normalized heuristic in ``[0, 1]``: higher means the target
    is more likely or better able to answer the action. It is policy-side
    estimation, never a legality decision. When covered, resource-aware generic
    policies use it in place of their public hand-count response proxy.
    """

    actor: PlayerId
    target: PlayerId
    action: ActionView

    def involved_players(self) -> tuple[PlayerId, ...]:
        return tuple(dict.fromkeys((self.actor, self.target)))


@dataclass(frozen=True, slots=True)
class PlayerAssessmentQuery:
    """Estimate a heuristic public dimension for one player.

    ``threat`` and ``growth`` are higher-is-stronger capability estimates.
    ``survival`` is a higher-is-risker exposure estimate within ``[0, 1]``.
    """

    player: PlayerId
    dimension: Literal["threat", "survival", "growth"]

    def __post_init__(self) -> None:
        if self.dimension not in {"threat", "survival", "growth"}:
            raise ValueError(f"unknown player assessment dimension {self.dimension!r}")

    def involved_players(self) -> tuple[PlayerId, ...]:
        return (self.player,)


@dataclass(frozen=True, slots=True)
class ResponseLikelihoodQuery:
    """Estimate whether a public responder is likely to answer an action.

    ``source`` and ``response_to`` identify the public pending action being
    answered, while ``beneficiary`` is the player protected or affected by the
    response. All fields come from typed public action semantics rather than
    localized prompt text.
    """

    responder: PlayerId
    source: PlayerId | None
    purpose: str | None
    name: str | None
    operation: str | None
    beneficiary: PlayerId | None = None
    response_to: str | None = None
    response_progress: ResponseProgress | None = None
    # The declared target of the requested use can be the assisting player.
    # Public only where the request explicitly disclosed it.
    use_target: PlayerId | None = None

    def involved_players(self) -> tuple[PlayerId, ...]:
        players: list[PlayerId] = [self.responder]
        if self.source is not None:
            players.append(self.source)
        if self.beneficiary is not None:
            players.append(self.beneficiary)
        if self.use_target is not None:
            players.append(self.use_target)
        return tuple(dict.fromkeys(players))


@dataclass(frozen=True, slots=True)
class BehaviorSignalQuery:
    """Interpret one structured public event as a heuristic behavior signal."""

    player: PlayerId
    event: PublicEvent

    def involved_players(self) -> tuple[PlayerId, ...]:
        return (self.player,)


type CognitionQuery = (
    ActionValueQuery
    | CardValueQuery
    | TargetValueQuery
    | TargetResponseQuery
    | PlayerAssessmentQuery
    | ResponseLikelihoodQuery
    | BehaviorSignalQuery
)


@dataclass(frozen=True, slots=True)
class CognitionEstimate:
    """Raw finite score returned by one contribution evaluator."""

    score: float
    confidence: float = 1.0
    reason: str = ""

    def __post_init__(self) -> None:
        for label, value in (("score", self.score), ("confidence", self.confidence)):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"cognition estimate {label} must be a number")
            if not math.isfinite(float(value)):
                raise ValueError(f"cognition estimate {label} must be finite")
        if not 0.0 <= float(self.confidence) <= 1.0:
            raise ValueError("cognition estimate confidence must be within [0, 1]")
        if not isinstance(self.reason, str):
            raise ValueError("cognition estimate reason must be a string")


@dataclass(frozen=True, slots=True)
class BehaviorEvidenceEstimate:
    """Skill-authored public behavior likelihood estimate for identity updates.

    ``role_rates`` are heuristic P(observed public event | role) guesses with a
    same-class ``peer_baseline``; they are calibrated and versioned by the
    owning ``CognitionContribution``, never treated as objective probabilities.
    """

    role_rates: Mapping[str, float]
    peer_baseline: float = 0.25
    smoothing: float = 1e-3
    reason: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.role_rates, Mapping) or not self.role_rates:
            raise ValueError("behavior evidence estimate needs non-empty role_rates")
        if not isinstance(self.reason, str):
            raise ValueError("behavior evidence estimate reason must be a string")
        IdentityEvidence.calibrated(
            evidence_id="validation",
            source="validation",
            actor=PlayerId(1),
            role_rates=self.role_rates,
            peer_baseline=self.peer_baseline,
            smoothing=self.smoothing,
            reason=self.reason,
        )
        object.__setattr__(
            self,
            "role_rates",
            MappingProxyType(dict(self.role_rates)),
        )


@dataclass(frozen=True, slots=True)
class AppliedCognitionEstimate:
    """One contribution estimate with stable source and scope attribution."""

    source: str
    skill_id: str | None
    score: float
    confidence: float
    reason: str
    general_id: str | None = None

    def to_dict(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "source": self.source,
            "skill_id": self.skill_id,
            "score": self.score,
            "confidence": self.confidence,
            "reason": self.reason,
        }
        if self.general_id is not None:
            payload["general_id"] = self.general_id
        return payload


@dataclass(frozen=True, slots=True)
class CognitionAssessment:
    """Aggregated heuristic result; ``score=None`` means not covered."""

    query_kind: str
    score: float | None
    confidence: float
    estimates: tuple[AppliedCognitionEstimate, ...]

    @property
    def covered(self) -> bool:
        return self.score is not None

    @property
    def sources(self) -> tuple[str, ...]:
        return tuple(item.source for item in self.estimates)

    def to_dict(self) -> dict[str, object]:
        return {
            "query_kind": self.query_kind,
            "score": self.score,
            "confidence": self.confidence,
            "covered": self.covered,
            "estimates": [item.to_dict() for item in self.estimates],
        }


type CognitionEvaluation = CognitionEstimate | BehaviorEvidenceEstimate | None
Evaluator = Callable[[CognitionContext, CognitionQuery], CognitionEvaluation]


@dataclass(frozen=True, slots=True)
class CognitionContribution:
    """A versioned heuristic scoped to one public skill or general identity.

    Skill-scoped contributions are portable: they follow the public ``skills``
    tuple when another role gains or loses that skill. General-scoped
    contributions express cross-skill reasoning and activate only for a seat
    whose public stable ``general_id`` matches, even if its skill list changes.
    """

    contribution_id: str
    version: str
    skill_id: SkillId | str | None
    evaluate: Evaluator
    general_id: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.contribution_id, str) or not self.contribution_id.strip():
            raise ValueError("cognition contribution needs a non-empty id")
        if not isinstance(self.version, str) or not self.version.strip():
            raise ValueError("cognition contribution needs a non-empty version")
        if (self.skill_id is None) == (self.general_id is None):
            raise ValueError(
                "cognition contribution needs exactly one non-empty skill_id or general_id"
            )
        if self.skill_id is not None and (
            not isinstance(self.skill_id, str) or not self.skill_id.strip()
        ):
            raise ValueError("cognition contribution needs a non-empty skill_id")
        if self.general_id is not None and (
            not isinstance(self.general_id, str) or not self.general_id.strip()
        ):
            raise ValueError("cognition contribution needs a non-empty general_id")
        if not callable(self.evaluate):
            raise ValueError("cognition contribution evaluate must be callable")

    @classmethod
    def for_general(
        cls,
        *,
        contribution_id: str,
        version: str,
        general_id: str,
        evaluate: Evaluator,
    ) -> CognitionContribution:
        """Declare one general-scoped contribution without a dummy skill id."""

        return cls(
            contribution_id=contribution_id,
            version=version,
            skill_id=None,
            evaluate=evaluate,
            general_id=general_id,
        )

    @property
    def skill(self) -> SkillId:
        if self.skill_id is None:
            raise ValueError("general-scoped cognition contribution has no skill id")
        return SkillId(self.skill_id)

    @property
    def scope_key(self) -> str:
        if self.skill_id is not None:
            return f"skill:{self.skill_id}"
        return f"general:{self.general_id}"

    @property
    def source(self) -> str:
        return f"{self.contribution_id}@{self.version}"


class CognitionEngine:
    """Run visible-skill contributions over legal observation queries."""

    def __init__(self, contributions: Iterable[CognitionContribution]) -> None:
        by_skill: dict[SkillId, list[CognitionContribution]] = defaultdict(list)
        by_general: dict[str, list[CognitionContribution]] = defaultdict(list)
        seen: set[str] = set()
        for contribution in contributions:
            if not isinstance(contribution, CognitionContribution):
                raise TypeError("cognition engine needs CognitionContribution values")
            if contribution.contribution_id in seen:
                raise ValueError(
                    f"duplicate cognition contribution {contribution.contribution_id!r}"
                )
            seen.add(contribution.contribution_id)
            if contribution.skill_id is not None:
                by_skill[contribution.skill].append(contribution)
            else:
                assert contribution.general_id is not None
                by_general[contribution.general_id].append(contribution)
        self._by_skill = {
            skill: tuple(sorted(items, key=lambda item: item.source))
            for skill, items in by_skill.items()
        }
        self._by_general = {
            general_id: tuple(sorted(items, key=lambda item: item.source))
            for general_id, items in by_general.items()
        }

    @classmethod
    def from_mapping(
        cls, mapping: Mapping[SkillId, Iterable[CognitionContribution]]
    ) -> CognitionEngine:
        return cls(item for values in mapping.values() for item in values)

    @property
    def contributions(self) -> tuple[CognitionContribution, ...]:
        skill_items = tuple(
            item for skill in sorted(self._by_skill) for item in self._by_skill[skill]
        )
        general_items = tuple(
            item for general_id in sorted(self._by_general) for item in self._by_general[general_id]
        )
        return (*skill_items, *general_items)

    @property
    def fingerprint(self) -> str:
        """Stable content identity for the resolved contribution environment."""

        digest = hashlib.sha256()
        for contribution in self.contributions:
            digest.update(b"\0cognition\0")
            digest.update(contribution.scope_key.encode("utf-8"))
            digest.update(b"\0")
            digest.update(contribution.source.encode("utf-8"))
        return digest.hexdigest()

    @staticmethod
    def _apply_estimate(
        contribution: CognitionContribution,
        query: CognitionQuery,
        estimate: CognitionEvaluation,
        *,
        skill_id: str | None,
        general_id: str | None,
    ) -> AppliedCognitionEstimate | None:
        if estimate is None:
            return None
        if not isinstance(estimate, CognitionEstimate):
            msg = (
                f"cognition contribution {contribution.source} returned "
                "a non-CognitionEstimate value for a scalar cognition query"
            )
            raise TypeError(msg)
        normalized_probability = isinstance(
            query,
            (ResponseLikelihoodQuery, TargetResponseQuery),
        ) or (isinstance(query, PlayerAssessmentQuery) and query.dimension == "survival")
        if normalized_probability and not (0.0 <= float(estimate.score) <= 1.0):
            label = (
                "response likelihood"
                if isinstance(query, ResponseLikelihoodQuery)
                else "target response risk"
                if isinstance(query, TargetResponseQuery)
                else "survival assessment"
            )
            msg = f"{label} contribution {contribution.source} must return a score within [0, 1]"
            raise ValueError(msg)
        return AppliedCognitionEstimate(
            source=contribution.source,
            skill_id=skill_id,
            score=float(estimate.score),
            confidence=float(estimate.confidence),
            reason=estimate.reason,
            general_id=general_id,
        )

    def assess(self, context: CognitionContext, query: CognitionQuery) -> CognitionAssessment:
        if isinstance(query, BehaviorSignalQuery):
            msg = "BehaviorSignalQuery must be evaluated with CognitionEngine.behavior_evidence"
            raise ValueError(msg)
        visible: set[SkillId] = set()
        visible_generals: set[str] = set()
        for player in query.involved_players():
            visible.update(context.visible_skills(player))
            general_id = context.public_general_id(player)
            if general_id is not None:
                visible_generals.add(general_id)
        applied: list[AppliedCognitionEstimate] = []
        for skill in sorted(visible):
            for contribution in self._by_skill.get(skill, ()):
                estimate = contribution.evaluate(context, query)
                result = self._apply_estimate(
                    contribution,
                    query,
                    estimate,
                    skill_id=str(skill),
                    general_id=None,
                )
                if result is not None:
                    applied.append(result)
        for general_id in sorted(visible_generals):
            for contribution in self._by_general.get(general_id, ()):
                estimate = contribution.evaluate(context, query)
                result = self._apply_estimate(
                    contribution,
                    query,
                    estimate,
                    skill_id=None,
                    general_id=general_id,
                )
                if result is not None:
                    applied.append(result)
        kind = type(query).__name__
        if not applied:
            return CognitionAssessment(kind, None, 0.0, ())
        coverage = sum(item.confidence for item in applied) / len(applied)
        normalized_probability = isinstance(
            query,
            (ResponseLikelihoodQuery, TargetResponseQuery),
        ) or (isinstance(query, PlayerAssessmentQuery) and query.dimension == "survival")
        if normalized_probability:
            weight = sum(item.confidence for item in applied)
            if weight > 0:
                score = sum(item.score * item.confidence for item in applied) / weight
            else:
                score = sum(item.score for item in applied) / len(applied)
        else:
            score = sum(item.score for item in applied)
        return CognitionAssessment(kind, score, coverage, tuple(applied))

    def behavior_evidence(
        self,
        context: CognitionContext,
        event: PublicEvent,
    ) -> tuple[IdentityEvidence, ...]:
        """Run skill-authored behavior models for one legal public event.

        The event must already be present in the observer's ``public_events``.
        Callers integrating over historical events should only pass events seen
        after their observation baseline, so a newly visible skill is not
        retroactively treated as causing earlier events.
        """

        if event not in context.observation.public_events:
            msg = "authored behavior evidence requires an event from legal public history"
            raise ValueError(msg)
        if event.actor is None or event.actor == context.observation.observer:
            return ()
        actor_view = context.player(event.actor)
        if actor_view is None or not actor_view.alive:
            return ()
        query = BehaviorSignalQuery(event.actor, event)
        produced: list[IdentityEvidence] = []
        active: list[CognitionContribution] = [
            contribution
            for skill in sorted(context.visible_skills(event.actor))
            for contribution in self._by_skill.get(skill, ())
        ]
        actor_general_id = context.public_general_id(event.actor)
        if actor_general_id is not None:
            active.extend(self._by_general.get(actor_general_id, ()))
        for contribution in active:
            estimate = contribution.evaluate(context, query)
            if estimate is None:
                continue
            if not isinstance(estimate, BehaviorEvidenceEstimate):
                msg = (
                    f"behavior cognition contribution {contribution.source} returned "
                    "a non-BehaviorEvidenceEstimate value"
                )
                raise TypeError(msg)
            produced.append(
                IdentityEvidence.calibrated(
                    evidence_id=f"{contribution.contribution_id}:event:{event.sequence}",
                    source=contribution.source,
                    actor=event.actor,
                    role_rates=estimate.role_rates,
                    peer_baseline=estimate.peer_baseline,
                    smoothing=estimate.smoothing,
                    public_event_sequence=event.sequence,
                    reason=estimate.reason,
                )
            )
        return tuple(produced)


__all__ = [
    "ActionValueQuery",
    "AppliedCognitionEstimate",
    "BehaviorEvidenceEstimate",
    "BehaviorSignalQuery",
    "CardValueQuery",
    "CognitionAssessment",
    "CognitionContext",
    "CognitionContribution",
    "CognitionEngine",
    "CognitionEstimate",
    "CognitionEvaluation",
    "CognitionQuery",
    "Evaluator",
    "PlayerAssessmentQuery",
    "ResponseLikelihoodQuery",
    "TargetResponseQuery",
    "TargetValueQuery",
]
