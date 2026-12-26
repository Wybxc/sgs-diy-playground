"""Generic structured policy that consumes content-published cognition."""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Any

from sgs.contracts.action import (
    ActionView,
    CommitCardActionView,
    SelectCardActionView,
    UseActiveActionView,
    UseCardActionView,
)
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation

from ..cognition import (
    ActionValueQuery,
    AppliedCognitionEstimate,
    CardValueQuery,
    CognitionAssessment,
    CognitionContext,
    CognitionContribution,
    CognitionEngine,
    PlayerAssessmentQuery,
    ResponseLikelihoodQuery,
    TargetResponseQuery,
    TargetValueQuery,
)
from ..content import StrategyBundle
from ..response_planning import MaterialPlan, plan_response_materials
from ..threat import target_relation_direction
from ..valuation import (
    DEFAULT_PUBLIC_RESOURCE_MODEL,
    DEFENSIVE_CARDS,
    DefensiveAssistance,
    PublicResourceModel,
    ResourceEstimate,
)
from .structured import KNOWN_STRUCTURED_ACTION_KINDS, StructuredDevelopmentPolicy


@dataclass(frozen=True, slots=True)
class PolicyScoreSnapshot:
    """Selected/runner-up option scores for one direct policy choice."""

    selected_score: int
    runner_up_score: int | None
    score_margin: int | None
    compared_options: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "selected_score": self.selected_score,
            "runner_up_score": self.runner_up_score,
            "score_margin": self.score_margin,
            "compared_options": self.compared_options,
        }


@dataclass(frozen=True, slots=True)
class PolicyCognitionEvidence:
    """One applied public cognition estimate, kept as policy-side explanation."""

    query_kind: str
    source: str
    skill_id: str | None
    score: float
    confidence: float
    reason: str
    general_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "query_kind": self.query_kind,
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
class PolicyResponseGate:
    """Policy-side explanation for an optional response window decision."""

    mode: str
    accepted: bool
    score: float | None
    threshold: float | None
    sources: tuple[str, ...]
    payment_counts: tuple[tuple[str, int], ...] = ()
    assistance: DefensiveAssistance | None = None
    declared_use: tuple[int, int] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            **(
                {"declared_use": {"user": self.declared_use[0], "target": self.declared_use[1]}}
                if self.declared_use is not None
                else {}
            ),
            **({"payment_counts": dict(self.payment_counts)} if self.payment_counts else {}),
            **({"assistance": self.assistance.to_dict()} if self.assistance else {}),
            "mode": self.mode,
            "accepted": self.accepted,
            "score": self.score,
            "threshold": self.threshold,
            "sources": list(self.sources),
        }


@dataclass(frozen=True, slots=True)
class PolicyResourceScore:
    """An active option, including options rejected in favor of ending play."""

    handle: str
    estimate: ResourceEstimate
    total_score: int

    def to_dict(self) -> dict[str, Any]:
        return {"handle": self.handle, "total_score": self.total_score, **self.estimate.to_dict()}


@dataclass(frozen=True, slots=True)
class PolicyDecisionRationale:
    """Policy-side explanation for one decision; never a rule fact."""

    decision_id: int
    context: str
    choice_kind: str
    selected_kind: str
    selected_handle: str | None
    selected_label: str | None
    covered: bool
    sources: tuple[str, ...]
    fallback: str | None
    score_snapshot: PolicyScoreSnapshot | None = None
    cognition_evidence: tuple[PolicyCognitionEvidence, ...] = ()
    response_gate: PolicyResponseGate | None = None
    unknown_action_kinds: tuple[str, ...] = ()
    resource_scores: tuple[PolicyResourceScore, ...] = ()
    skipped_retries: tuple[tuple[str, int], ...] = ()
    """Current option handle and earlier selected decision in the same visible position."""

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision_id": self.decision_id,
            "context": self.context,
            "choice_kind": self.choice_kind,
            "selected_kind": self.selected_kind,
            "selected_handle": self.selected_handle,
            "selected_label": self.selected_label,
            "covered": self.covered,
            "sources": list(self.sources),
            "fallback": self.fallback,
            "score_snapshot": (
                None if self.score_snapshot is None else self.score_snapshot.to_dict()
            ),
            "cognition_evidence": [item.to_dict() for item in self.cognition_evidence],
            "response_gate": (None if self.response_gate is None else self.response_gate.to_dict()),
            "unknown_action_kinds": list(self.unknown_action_kinds),
            "resource_scores": [row.to_dict() for row in self.resource_scores],
            "skipped_retries": [
                {"handle": handle, "attempted_at": earlier}
                for handle, earlier in self.skipped_retries
            ],
        }


@dataclass(frozen=True, slots=True)
class PolicyTelemetry:
    """In-memory policy coverage/rationale record, separate from rule traces."""

    decisions: tuple[PolicyDecisionRationale, ...]

    @property
    def total_decisions(self) -> int:
        return len(self.decisions)

    @property
    def covered_decisions(self) -> int:
        return sum(1 for item in self.decisions if item.covered)

    @property
    def uncovered_rate(self) -> float | None:
        if not self.decisions:
            return None
        return 1 - self.covered_decisions / len(self.decisions)

    @property
    def fallback_counts(self) -> dict[str, int]:
        counts = Counter(item.fallback for item in self.decisions if item.fallback is not None)
        return dict(sorted(counts.items()))

    @property
    def unknown_selected_decisions(self) -> int:
        return sum(1 for item in self.decisions if item.unknown_action_kinds)

    @property
    def unknown_selected_rate(self) -> float | None:
        if not self.decisions:
            return None
        return self.unknown_selected_decisions / len(self.decisions)

    @property
    def unknown_action_kind_counts(self) -> dict[str, int]:
        counts = Counter(kind for item in self.decisions for kind in item.unknown_action_kinds)
        return dict(sorted(counts.items()))

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_decisions": self.total_decisions,
            "covered_decisions": self.covered_decisions,
            "uncovered_rate": self.uncovered_rate,
            "fallback_counts": self.fallback_counts,
            "unknown_selected_decisions": self.unknown_selected_decisions,
            "unknown_selected_rate": self.unknown_selected_rate,
            "unknown_action_kind_counts": self.unknown_action_kind_counts,
            "decisions": [item.to_dict() for item in self.decisions],
        }


class CognitiveStructuredPolicy(StructuredDevelopmentPolicy):
    """Generic baseline whose action/option scores receive visible-skill estimates.

    The policy contains no general-specific or skill-specific rules. New content
    behavior comes from versioned ``CognitionContribution`` declarations loaded
    into this policy's deterministic bundle; with no contributions it remains a
    legal structured-baseline fallback and records uncovered decisions.
    """

    policy_id = "cognitive-structured"

    def __init__(
        self,
        bundle: StrategyBundle | None = None,
        *,
        contributions: Iterable[CognitionContribution] | None = None,
        cognition: CognitionEngine | None = None,
        response_accept_threshold: float = 0.35,
        survival_retention_weight: float = 30.0,
        resource_model: PublicResourceModel | None = DEFAULT_PUBLIC_RESOURCE_MODEL,
    ) -> None:
        super().__init__()
        if bundle is not None and contributions is not None:
            raise ValueError("pass either a strategy bundle or explicit contributions")
        if cognition is not None and contributions is not None:
            raise ValueError("pass either a shared cognition engine or explicit contributions")
        if cognition is not None and not isinstance(cognition, CognitionEngine):
            raise TypeError("cognition must be a CognitionEngine or None")
        if bundle is not None and not isinstance(bundle, StrategyBundle):
            raise TypeError("bundle must be a StrategyBundle or None")
        if isinstance(response_accept_threshold, bool) or not isinstance(
            response_accept_threshold, (int, float)
        ):
            raise ValueError("response_accept_threshold must be numeric")
        if not 0.0 <= float(response_accept_threshold) <= 1.0:
            raise ValueError("response_accept_threshold must be within [0, 1]")
        if resource_model is not None and not isinstance(resource_model, PublicResourceModel):
            raise TypeError("resource_model must be a PublicResourceModel or None")
        if isinstance(survival_retention_weight, bool) or not isinstance(
            survival_retention_weight, (int, float)
        ):
            raise ValueError("survival_retention_weight must be numeric")
        if not 0.0 <= float(survival_retention_weight) <= 100.0:
            raise ValueError("survival_retention_weight must be within [0, 100]")
        self._response_accept_threshold = float(response_accept_threshold)
        self._survival_retention_weight = float(survival_retention_weight)
        self._resource_model = resource_model
        self._bundle = bundle
        if contributions is not None:
            items = tuple(contributions)
            self._engine = CognitionEngine(items)
            seed = hashlib.sha256()
            for item in sorted(items, key=lambda value: value.source):
                scope = item.skill_id if item.skill_id is not None else f"general:{item.general_id}"
                seed.update(f"{scope}:{item.source}".encode())
            self._version = (
                f"10@{seed.hexdigest()[:16]}+resource:{self._resource_source()}"
                f"+survival:{self._survival_retention_weight:g}"
                f"+response_gate:{self._response_accept_threshold:g}"
            )
        else:
            shared_bundle = None if bundle is None else bundle.cognition_engine()
            if cognition is not None:
                if (
                    shared_bundle is not None
                    and cognition.contributions != shared_bundle.contributions
                ):
                    raise ValueError("shared cognition does not match the strategy bundle")
                self._engine = cognition
                environment = (
                    shared_bundle.fingerprint
                    if shared_bundle is not None
                    else cognition.fingerprint
                )
            else:
                if shared_bundle is not None:
                    self._engine = shared_bundle
                    environment = bundle.fingerprint if bundle is not None else ""
                else:
                    self._engine = StrategyBundle().cognition_engine()
                    environment = StrategyBundle().fingerprint
            self._version = (
                f"10@{environment[:16]}+resource:{self._resource_source()}"
                f"+survival:{self._survival_retention_weight:g}"
                f"+response_gate:{self._response_accept_threshold:g}"
            )
        self._active_context: CognitionContext | None = None
        self._used_sources: set[str] = set()
        self._rationales: list[PolicyDecisionRationale] = []
        self._capture_option_scores = False
        self._current_score_snapshot: PolicyScoreSnapshot | None = None
        self._current_cognition_evidence: dict[tuple[object, ...], PolicyCognitionEvidence] = {}
        self._current_response_gate: PolicyResponseGate | None = None
        self._active_estimates: dict[ActionView, ResourceEstimate] = {}
        self._resource_scores: list[PolicyResourceScore] = []

    @property
    def version(self) -> str:
        return self._version

    @property
    def telemetry(self) -> PolicyTelemetry:
        return PolicyTelemetry(tuple(self._rationales))

    @property
    def contributions(self) -> tuple[CognitionContribution, ...]:
        return self._engine.contributions

    @property
    def cognition_engine(self) -> CognitionEngine:
        """The immutable public cognition index shared by this policy instance."""

        return self._engine

    @property
    def resource_model(self) -> PublicResourceModel | None:
        return self._resource_model

    def _resource_source(self) -> str:
        return "none" if self._resource_model is None else self._resource_model.source

    @staticmethod
    def _selection_label(choice: ChoiceView, selection: Selection) -> str | None:
        labels: dict[str, str] = {}

        def collect(view: ChoiceView) -> None:
            labels.update({option.handle: option.label for option in view.options})
            for child in view.children:
                collect(child)

        collect(choice)
        selected: list[str] = []

        def visit(part: Selection) -> None:
            if part.handle is not None and part.handle in labels:
                selected.append(labels[part.handle])
            for item in part.items:
                visit(item)

        visit(selection)
        unique = tuple(dict.fromkeys(selected))
        return " + ".join(unique) if unique else None

    def _record_assessment(self, assessment: CognitionAssessment) -> None:
        self._used_sources.update(assessment.sources)
        for item in assessment.estimates:
            evidence = self._policy_evidence(assessment.query_kind, item)
            key: tuple[object, ...] = (
                evidence.query_kind,
                evidence.source,
                evidence.skill_id,
                evidence.general_id,
                evidence.score,
                evidence.confidence,
                evidence.reason,
            )
            self._current_cognition_evidence.setdefault(key, evidence)

    @staticmethod
    def _policy_evidence(
        query_kind: str,
        estimate: AppliedCognitionEstimate,
    ) -> PolicyCognitionEvidence:
        return PolicyCognitionEvidence(
            query_kind=query_kind,
            source=estimate.source,
            skill_id=estimate.skill_id,
            score=estimate.score,
            confidence=estimate.confidence,
            reason=estimate.reason,
            general_id=estimate.general_id,
        )

    def _assess_covered_score(self, query: Any) -> float | None:
        context = self._active_context
        if context is None:
            return None
        assessment = self._engine.assess(context, query)
        if not assessment.covered or assessment.score is None:
            return None
        self._record_assessment(assessment)
        return assessment.score

    def _assess_score(self, query: Any) -> float:
        score = self._assess_covered_score(query)
        return 0.0 if score is None else score

    def _active_estimate(
        self, observation: Observation, action: UseActiveActionView
    ) -> ResourceEstimate | None:
        estimate = super()._active_estimate(observation, action)
        if estimate is not None and self._resource_model is not None:
            self._used_sources.add(self._resource_model.source)
            if self._capture_option_scores:
                self._active_estimates[action] = estimate
        return estimate

    def _action_score(self, observation: Observation, action: ActionView) -> int:
        base = super()._action_score(observation, action)
        resource_delta = 0
        model = self._resource_model
        if model is not None:
            resource_delta = model.self_resource_action_score(observation, action)
            if resource_delta:
                self._used_sources.add(model.source)
        context = self._active_context
        if context is None:
            return round(base + resource_delta)
        delta = float(resource_delta) + self._assess_score(
            ActionValueQuery(
                actor=PlayerId(observation.observer),
                action=action,
            )
        )
        if isinstance(action, UseCardActionView):
            material_zone = action.materials[0].zone if action.materials else None
            delta += self._assess_score(
                CardValueQuery(
                    owner=PlayerId(action.user),
                    name=action.name,
                    operation=action.operation,
                    zone=material_zone,
                    source_skill=action.source_skill,
                )
            )
            hostile_targets = target_relation_direction(action.name) > 0
            for target in action.targets:
                if target == action.user:
                    continue
                target_id = PlayerId(target)
                delta += self._assess_score(
                    TargetValueQuery(
                        actor=PlayerId(action.user),
                        target=target_id,
                        action=action,
                    )
                )
                if hostile_targets:
                    delta += 0.5 * self._assess_score(
                        PlayerAssessmentQuery(player=target_id, dimension="threat")
                    )
                    delta += 0.35 * self._assess_score(
                        PlayerAssessmentQuery(player=target_id, dimension="growth")
                    )
            model = self._resource_model
            if model is not None and model.target_pressure_applies(action.name):
                for target in action.targets:
                    if target == action.user:
                        continue
                    target_id = PlayerId(target)
                    response_risk = self._assess_covered_score(
                        TargetResponseQuery(
                            actor=PlayerId(action.user),
                            target=target_id,
                            action=action,
                        )
                    )
                    if response_risk is not None:
                        bonus = round(
                            model.target_pressure_weight * (1.0 - min(1.0, max(0.0, response_risk)))
                        )
                    else:
                        bonus = model.target_pressure_bonus(observation, target_id)
                    if bonus:
                        delta += bonus
                        self._used_sources.add(model.source)
        elif isinstance(action, CommitCardActionView):
            delta += self._assess_score(
                CardValueQuery(
                    owner=PlayerId(action.player),
                    name=action.name,
                    operation=action.operation,
                    source_skill=action.source_skill,
                )
            )
        elif isinstance(action, SelectCardActionView) and action.card is not None:
            delta += self._assess_score(
                CardValueQuery(
                    owner=PlayerId(observation.observer),
                    name=action.card.name,
                    operation=action.intent,
                    zone=action.zone,
                )
            )
            model = self._resource_model
            if model is not None:
                bonus = model.retention_bonus(
                    observation,
                    PlayerId(observation.observer),
                    action,
                )
                if bonus:
                    delta += bonus
                    self._used_sources.add(model.source)
            if (
                action.visibility == "own"
                and action.zone in {"hand", "equipment"}
                and action.intent in {"discard", "select"}
                and action.card.name in DEFENSIVE_CARDS
            ):
                risk = self._assess_score(
                    PlayerAssessmentQuery(
                        player=PlayerId(observation.observer),
                        dimension="survival",
                    )
                )
                if risk > 0:
                    delta += self._survival_retention_weight * min(risk, 1.0)
        return round(base + delta)

    @staticmethod
    def _response_query(choice: ChoiceView) -> ResponseLikelihoodQuery | None:
        """Recognize an optional typed card-response offer without parsing labels."""

        if choice.kind != "optional" or len(choice.children) != 1:
            return None
        inner = choice.children[0]
        if inner.kind != "options" or not inner.options:
            return None
        actions: list[CommitCardActionView] = []
        for option in inner.options:
            if option.action is None:
                return None
            action = option.action.typed()
            if not isinstance(action, CommitCardActionView) or action.purpose is None:
                return None
            actions.append(action)
        identities = {
            (
                action.player,
                action.operation,
                action.purpose,
                action.beneficiary,
                action.source_player,
                action.response_to,
                action.response_progress,
                action.use_target,
            )
            for action in actions
        }
        if len(identities) != 1:
            return None
        first = actions[0]
        # Several Slash faces may be eligible for the same assisted play
        # or use. Never infer one common name from an arbitrary first row.
        names = {action.name for action in actions}
        if len(names) > 1 and not (
            first.beneficiary not in (None, first.player)
            and (
                first.purpose == "slash_play"
                or (first.purpose == "slash_use" and first.use_target is not None)
            )
        ):
            return None
        return ResponseLikelihoodQuery(
            responder=PlayerId(first.player),
            source=None if first.source_player is None else PlayerId(first.source_player),
            purpose=first.purpose,
            name=first.name if len(names) == 1 else None,
            operation=first.operation,
            beneficiary=None if first.beneficiary is None else PlayerId(first.beneficiary),
            response_to=first.response_to,
            response_progress=first.response_progress,
            use_target=None if first.use_target is None else PlayerId(first.use_target),
        )

    def _resource_response_preference(
        self,
        observation: Observation,
        query: ResponseLikelihoodQuery,
    ) -> bool | DefensiveAssistance | None:
        model = self._resource_model
        if model is None:
            return None
        if query.purpose == "nullify":
            return model.nullify_decision(
                observer=PlayerId(observation.observer),
                beneficiary=query.beneficiary,
                pending_card_name=query.response_to,
                relationships={},
            )
        return None

    def _use_material_plan(
        self, observation: Observation, choice: ChoiceView, plan: MaterialPlan, source: str
    ) -> Selection:
        self._used_sources.add(source)
        self._current_response_gate = PolicyResponseGate(
            mode="disjoint_response_materials",
            accepted=bool(plan.compatible),
            score=None,
            threshold=None,
            sources=(source,),
            payment_counts=tuple(plan.counts().items()),
        )
        if not plan.compatible:
            return Selection("none")
        # Keep original handles. Only the policy's ranking input changes.
        menu = replace(choice.children[0], options=plan.compatible)
        return Selection("some", items=(self._select_option(observation, menu),))

    def _select(
        self,
        observation: Observation,
        request: DecisionRequest,
        choice: ChoiceView,
    ) -> Selection:
        context = self._active_context
        if context is not None and choice.kind == "optional":
            query = self._response_query(choice)
            if query is not None:
                assessment = self._engine.assess(context, query)
                if assessment.covered and assessment.score is not None:
                    self._record_assessment(assessment)
                    accepted = assessment.score >= self._response_accept_threshold
                    self._current_response_gate = PolicyResponseGate(
                        mode="cognition_threshold",
                        accepted=accepted,
                        score=float(assessment.score),
                        threshold=self._response_accept_threshold,
                        sources=assessment.sources,
                    )
                    if not accepted:
                        return Selection("none")
                    inner = self._select(observation, request, choice.children[0])
                    return Selection("some", items=(inner,))
                model = self._resource_model
                # An optional provider can see the declared use target. The
                # answer concerns our payment, not whether the attack will hit.
                if (
                    model is not None
                    and model.avoid_funding_self_attack
                    and query.purpose == "slash_use"
                    and query.operation == "play"
                    and query.use_target == query.responder == observation.observer
                    and query.beneficiary is not None
                    and query.beneficiary != query.responder
                    and query.beneficiary in observation.alive
                    and query.responder in observation.alive
                    and not choice.opaque_constraints
                    and not choice.children[0].opaque_constraints
                ):
                    self._used_sources.add(model.source)
                    self._current_response_gate = PolicyResponseGate(
                        mode="avoid_funding_self_attack",
                        accepted=False,
                        score=None,
                        threshold=None,
                        sources=(model.source,),
                        declared_use=(int(query.beneficiary), int(query.responder)),
                    )
                    return Selection("none")
                preference = self._resource_response_preference(observation, query)
                if preference is not None and model is not None:
                    self._used_sources.add(model.source)
                    assistance = preference if isinstance(preference, DefensiveAssistance) else None
                    accepted = (
                        preference.accepted
                        if isinstance(preference, DefensiveAssistance)
                        else preference
                    )
                    self._current_response_gate = PolicyResponseGate(
                        mode="defensive_assistance" if assistance else "resource_preference",
                        accepted=accepted,
                        assistance=assistance,
                        score=None,
                        threshold=None,
                        sources=tuple(sorted(self._used_sources)),
                    )
                    if not accepted:
                        return Selection("none")
                    inner = self._select(observation, request, choice.children[0])
                    return Selection("some", items=(inner,))
            model = self._resource_model
            if model is not None and model.plan_consecutive_responses:
                plan = plan_response_materials(observation.observer, choice)
                if plan is not None and len(plan.compatible) < plan.offered:
                    return self._use_material_plan(observation, choice, plan, model.source)
        return super()._select(observation, request, choice)

    @staticmethod
    def _unknown_selected_action_kinds(
        choice: ChoiceView,
        selection: Selection,
    ) -> tuple[str, ...]:
        kinds: dict[str, str] = {}

        def collect(view: ChoiceView) -> None:
            for option in view.options:
                if option.action is not None:
                    kinds[option.handle] = option.action.kind
            for child in view.children:
                collect(child)

        collect(choice)
        selected: set[str] = set()

        def visit(part: Selection) -> None:
            if part.handle is not None and part.handle in kinds:
                selected.add(kinds[part.handle])
            for item in part.items:
                visit(item)

        visit(selection)
        return tuple(sorted(kind for kind in selected if kind not in KNOWN_STRUCTURED_ACTION_KINDS))

    def _select_option(self, observation: Observation, choice: ChoiceView) -> Selection:
        if not self._capture_option_scores or not choice.options or choice.opaque_constraints:
            return super()._select_option(observation, choice)
        scored = [
            (self._option_score(observation, option), index, option)
            for index, option in enumerate(choice.options)
        ]
        for score, _, option in scored:
            if option.action is not None and option.action in self._active_estimates:
                self._resource_scores.append(
                    PolicyResourceScore(option.handle, self._active_estimates[option.action], score)
                )
        ascending = self._uses_ascending_order(choice.options)
        if ascending:
            ranked = sorted(scored, key=lambda item: (item[0], item[1]))
        else:
            ranked = sorted(scored, key=lambda item: (-item[0], item[1]))
        selected_score, _index, selected = ranked[0]
        runner_up_score = ranked[1][0] if len(ranked) > 1 else None
        self._current_score_snapshot = PolicyScoreSnapshot(
            selected_score=selected_score,
            runner_up_score=runner_up_score,
            score_margin=(
                None if runner_up_score is None else abs(selected_score - runner_up_score)
            ),
            compared_options=len(ranked),
        )
        return pick(selected.handle)

    async def decide(
        self,
        observation: Observation,
        request: DecisionRequest,
        choice: ChoiceView,
    ) -> Selection:
        self._active_context = CognitionContext(observation, request.context)
        self._used_sources = set()
        self._capture_option_scores = (
            choice.kind in {"options", "optional"} and not choice.opaque_constraints
        )
        self._current_score_snapshot = None
        self._current_cognition_evidence = {}
        self._current_response_gate = None
        try:
            selection = self._decide_current(observation, request, choice)
            resource_scores = tuple(self._resource_scores)
            score_snapshot = self._current_score_snapshot
            cognition_evidence = tuple(self._current_cognition_evidence.values())
            response_gate = self._current_response_gate
            unknown_action_kinds = self._unknown_selected_action_kinds(choice, selection)
        finally:
            self._capture_option_scores = False
            self._active_estimates.clear()
            self._resource_scores.clear()
            self._current_score_snapshot = None
            self._current_cognition_evidence = {}
            self._current_response_gate = None
            self._active_context = None
        if choice.opaque_constraints and choice.kind in {"options", "subset"}:
            fallback: str | None = "legal_completion"
        elif (
            choice.kind == "optional"
            and not self._used_sources
            and request.context.reason.endswith("/nullify")
            and selection.kind == "none"
        ):
            fallback = "baseline_nullify_decline"
        elif not self._used_sources:
            fallback = "unchanged_play" if self._skipped_retries else "no_cognitive_contribution"
        else:
            fallback = None
        self._rationales.append(
            PolicyDecisionRationale(
                decision_id=int(request.context.decision_id),
                context=request.context.reason,
                choice_kind=choice.kind,
                selected_kind=selection.kind,
                selected_handle=selection.handle,
                selected_label=self._selection_label(choice, selection),
                covered=bool(self._used_sources),
                sources=tuple(sorted(self._used_sources)),
                fallback=fallback,
                score_snapshot=score_snapshot,
                cognition_evidence=cognition_evidence,
                response_gate=response_gate,
                unknown_action_kinds=unknown_action_kinds,
                skipped_retries=self._skipped_retries,
                resource_scores=resource_scores,
            )
        )
        return selection


__all__ = [
    "CognitiveStructuredPolicy",
    "PolicyCognitionEvidence",
    "PolicyDecisionRationale",
    "PolicyResourceScore",
    "PolicyResponseGate",
    "PolicyScoreSnapshot",
    "PolicyTelemetry",
]
