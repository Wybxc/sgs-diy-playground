"""Structured policy combining public cognition with exact identity beliefs."""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping

from sgs.contracts.action import ActionView, SelectCardActionView, UseCardActionView
from sgs.contracts.choice import ChoiceView, Selection
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionContext, DecisionRequest, Observation

from ..behavior import (
    DEFAULT_PUBLIC_BEHAVIOR_MODELS,
    PublicBehaviorModel,
)
from ..cognition import (
    CognitionContext,
    CognitionContribution,
    CognitionEngine,
    ResponseLikelihoodQuery,
)
from ..content import StrategyBundle
from ..identity import IdentityBelief, IdentityEvidence
from ..relations import RelationshipAssessment, assess_relationships
from ..threat import (
    DEFAULT_PUBLIC_THREAT_MODEL,
    PublicThreatModel,
    identity_target_relation_score,
)
from ..valuation import DEFAULT_PUBLIC_RESOURCE_MODEL, DefensiveAssistance, PublicResourceModel
from .cognitive import CognitiveStructuredPolicy


class BeliefStructuredPolicy(CognitiveStructuredPolicy):
    """Cognitive policy using public identity/relationship estimates.

    Non-identity observations (for example fixtures without role data) fall back
    to the parent policy's legal behavior and leave identity state unavailable.
    Behavioral evidence is only installed explicitly from public observations
    or caller-supplied public likelihood models; no engine access is available.
    """

    policy_id = "belief-structured"

    def __init__(
        self,
        bundle: StrategyBundle | None = None,
        *,
        contributions: Iterable[CognitionContribution] | None = None,
        cognition: CognitionEngine | None = None,
        identity_weight: float = 18.0,
        behavior_models: Iterable[PublicBehaviorModel] | None = None,
        resource_model: PublicResourceModel | None = DEFAULT_PUBLIC_RESOURCE_MODEL,
        threat_model: PublicThreatModel | None = DEFAULT_PUBLIC_THREAT_MODEL,
    ) -> None:
        super().__init__(
            bundle,
            contributions=contributions,
            cognition=cognition,
            resource_model=resource_model,
        )
        if threat_model is not None and not isinstance(threat_model, PublicThreatModel):
            raise TypeError("threat_model must be a PublicThreatModel or None")
        if isinstance(identity_weight, bool) or not isinstance(identity_weight, (int, float)):
            raise ValueError("identity_weight must be numeric")
        if identity_weight < 0:
            raise ValueError("identity_weight must be non-negative")
        self._identity_weight = float(identity_weight)
        raw_models = (
            DEFAULT_PUBLIC_BEHAVIOR_MODELS if behavior_models is None else tuple(behavior_models)
        )
        if any(not isinstance(model, PublicBehaviorModel) for model in raw_models):
            raise TypeError("behavior_models must contain PublicBehaviorModel values")
        sources = [model.source for model in raw_models]
        if len(sources) != len(set(sources)):
            raise ValueError("behavior_models contain duplicate model sources")
        self._behavior_models = tuple(raw_models)
        self._threat_model = threat_model
        self._identity_evidence: list[IdentityEvidence] = []
        self._seen_evidence_ids: set[str] = set()
        self._seen_public_event_sequences: set[int] = set()
        self._authored_behavior_baseline: frozenset[int] | None = None
        self._current_belief: IdentityBelief | None = None
        self._current_relationships: dict[PlayerId, RelationshipAssessment] = {}

    @property
    def version(self) -> str:
        seed = "|".join(sorted(model.source for model in self._behavior_models))
        digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:12]
        threat = "none" if self._threat_model is None else self._threat_model.source
        return (
            f"8+{super().version}+behavior:{digest}+threat:{threat}"
            f"+identity_weight:{self._identity_weight:g}"
        )

    @property
    def behavior_models(self) -> tuple[PublicBehaviorModel, ...]:
        return self._behavior_models

    @property
    def threat_model(self) -> PublicThreatModel | None:
        return self._threat_model

    @property
    def current_belief(self) -> IdentityBelief | None:
        return self._current_belief

    @property
    def current_relationships(self) -> Mapping[PlayerId, RelationshipAssessment]:
        return dict(self._current_relationships)

    def observe_identity_evidence(self, evidence: IdentityEvidence) -> None:
        """Record one public behavior likelihood for future belief updates."""

        if not isinstance(evidence, IdentityEvidence):
            raise TypeError("identity evidence must be IdentityEvidence")
        if evidence.evidence_id in self._seen_evidence_ids:
            return
        self._seen_evidence_ids.add(evidence.evidence_id)
        self._identity_evidence.append(evidence)

    def _belief_for(
        self,
        observation: Observation,
        decision_context: DecisionContext,
    ) -> IdentityBelief | None:
        belief = IdentityBelief.from_observation(observation)
        if belief is None:
            return None
        if self._authored_behavior_baseline is None:
            self._authored_behavior_baseline = frozenset(
                event.sequence for event in observation.public_events
            )
        cognition_context = CognitionContext(observation, decision_context)
        for public_event in sorted(
            observation.public_events,
            key=lambda event: event.sequence,
        ):
            if public_event.sequence in self._seen_public_event_sequences:
                continue
            self._seen_public_event_sequences.add(public_event.sequence)
            for model in self._behavior_models:
                evidence = model.evidence_for(observation, public_event)
                if evidence is not None:
                    self.observe_identity_evidence(evidence)
            if public_event.sequence not in self._authored_behavior_baseline:
                for evidence in self._engine.behavior_evidence(cognition_context, public_event):
                    self.observe_identity_evidence(evidence)
        seated = set(belief.players)
        for evidence in self._identity_evidence:
            if evidence.actor not in seated:
                continue
            belief = belief.update(evidence)
        return belief

    async def decide(
        self,
        observation: Observation,
        request: DecisionRequest,
        choice: ChoiceView,
    ) -> Selection:
        belief = self._belief_for(observation, request.context)
        self._current_belief = belief
        self._current_relationships = {} if belief is None else assess_relationships(belief)
        return await super().decide(observation, request, choice)

    def _action_score(self, observation: Observation, action: ActionView) -> int:
        base = super()._action_score(observation, action)
        if not self._current_relationships:
            return base
        delta = 0.0
        if isinstance(action, UseCardActionView):
            relation_score = identity_target_relation_score(
                observation=observation,
                actor=PlayerId(action.user),
                targets=action.targets,
                card_name=action.name,
                relationships=self._current_relationships,
                threat_model=self._threat_model,
            )
            if relation_score:
                self._record_identity_sources()
                if self._threat_model is not None:
                    self._used_sources.add(self._threat_model.source)
                delta += self._identity_weight * relation_score
        elif isinstance(action, SelectCardActionView) and self._threat_model is not None:
            bonus = self._threat_model.defensive_retention_bonus(
                observation,
                PlayerId(observation.observer),
                action,
                self._current_relationships,
            )
            if bonus:
                delta += bonus
                self._used_sources.add(self._threat_model.source)
        return round(base + delta)

    def _record_identity_sources(self) -> None:
        self._used_sources.add("identity-belief@1")
        self._used_sources.add("identity-relations@1")
        for applied in self._current_belief.evidence if self._current_belief else ():
            self._used_sources.add(f"identity-evidence:{applied.evidence.source}")

    def _resource_response_preference(
        self,
        observation: Observation,
        query: ResponseLikelihoodQuery,
    ) -> bool | DefensiveAssistance | None:
        model = self._resource_model
        if model is None:
            return None
        if (
            query.purpose in ("evade", "slash_play")
            and query.operation == "play"
            and query.responder == observation.observer
        ):
            assistance = model.defensive_assistance(
                observation,
                beneficiary=query.beneficiary,
                relationships=self._current_relationships,
            )
            if assistance is not None:
                self._record_identity_sources()
            return assistance
        if query.purpose == "dying_rescue":
            if query.beneficiary is None:
                return None
            decision = model.rescue_decision(
                observer=PlayerId(observation.observer),
                beneficiary=query.beneficiary,
                relationships=self._current_relationships,
            )
            if decision is not None and self._current_relationships:
                self._record_identity_sources()
            return decision
        if query.purpose == "nullify":
            decision = model.nullify_decision(
                observer=PlayerId(observation.observer),
                beneficiary=query.beneficiary,
                pending_card_name=query.response_to,
                relationships=self._current_relationships,
            )
            if decision is not None and self._current_relationships:
                self._record_identity_sources()
            return decision
        return None


__all__ = ["BeliefStructuredPolicy"]
