"""Trace-first development analysis over saved semantic trajectories.

This module never constructs a runtime, executes rules, or replays decisions.
It consumes only serialized ``TraceDocument`` values and public trace errors.
All built-in and externally supplied metrics are read-only and preserve event,
decision, invocation, resolution and rule-effect locators for auditability.

The report is a development analytical artifact. It separates observed trace
facts, descriptive statistics, censored endpoints, failed runs and unavailable
observations; it never turns capped or failed runs into wins or losses.
"""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from sgs.contracts.action import CommitCardActionView, UseActiveActionView, UseCardActionView
from sgs.contracts.choice import ChoiceView, Selection
from sgs.contracts.ids import ResolutionId
from sgs.contracts.trace import (
    DecisionRecord,
    EventRecord,
    InvocationRecord,
    ResolutionRecord,
    RuleEffectRecord,
    SetValue,
    StateRecord,
    TraceDocument,
)

from .development_diagnostics import (
    SkillMode,
    TraceDiagnostic,
    _rule_effect_belongs_to_skill,
    analyze_trace,
)
from .draft_evidence import draft_evidence

TRACE_REPORT_SCHEMA = "sgs.trace-report/1"
_SUCCESS_STATUSES = frozenset({"development-terminal", "reference-terminal", "capped"})
_TERMINAL_STATUSES = frozenset({"development-terminal", "reference-terminal"})
_FAILED_STATUSES = frozenset({"invalid-policy", "rule-violation", "simulation-error"})
_INTERACTION_EVENT_TIMINGS = frozenset(
    {
        "card_committed",
        "damage.after",
        "healed",
        "death",
        "judgment",
        "delayed_trick.resolved",
    }
)


@dataclass(frozen=True, slots=True)
class TraceLocator:
    """Stable pointer back to one public record in a saved trace."""

    game_id: str
    seed: int
    seq: int
    event_id: int | None = None
    decision_id: int | None = None
    invocation_id: int | None = None
    resolution_id: int | None = None
    rule_effect_id: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "game_id": self.game_id,
            "seed": self.seed,
            "seq": self.seq,
            "event_id": self.event_id,
            "decision_id": self.decision_id,
            "invocation_id": self.invocation_id,
            "resolution_id": self.resolution_id,
            "rule_effect_id": self.rule_effect_id,
        }


@dataclass(frozen=True, slots=True)
class MetricObservation:
    """Value produced by one composable trace metric and its raw evidence."""

    value: Any
    unit: str = "count"
    evidence: tuple[TraceLocator, ...] = ()
    unavailable_reason: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.unit, str) or not self.unit.strip():
            raise ValueError("metric observation unit must be a non-empty string")
        if self.unavailable_reason is not None and (
            not isinstance(self.unavailable_reason, str) or not self.unavailable_reason.strip()
        ):
            raise ValueError("metric observation unavailable_reason must be a non-empty string")
        if not isinstance(self.evidence, tuple) or any(
            not isinstance(locator, TraceLocator) for locator in self.evidence
        ):
            raise ValueError("metric observation evidence must be a tuple of TraceLocator")

    @property
    def available(self) -> bool:
        return self.unavailable_reason is None

    def to_dict(self) -> dict[str, Any]:
        return {
            "value": self.value,
            "unit": self.unit,
            "available": self.available,
            "unavailable_reason": self.unavailable_reason,
            "evidence": [locator.to_dict() for locator in self.evidence],
        }


@dataclass(frozen=True, slots=True)
class TraceMetric:
    """A read-only dataset extension supplied by an external analyst or agent."""

    name: str
    description: str
    compute: Callable[[TraceDocument], MetricObservation]

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("trace metric name must be a non-empty string")
        if not isinstance(self.description, str) or not self.description.strip():
            raise ValueError("trace metric description must be a non-empty string")
        if not callable(self.compute):
            raise ValueError("trace metric compute must be callable")


def locate_record(document: TraceDocument, record: Any) -> TraceLocator:
    """Return the public locator for any trace record carrying ``seq``."""

    raw_invocation = getattr(record, "invocation_id", None)
    return TraceLocator(
        game_id=document.game_id,
        seed=document.seed,
        seq=int(record.seq),
        event_id=int(record.id) if isinstance(record, EventRecord) else None,
        decision_id=int(record.decision_id) if isinstance(record, DecisionRecord) else None,
        invocation_id=int(raw_invocation)
        if isinstance(raw_invocation, int) and not isinstance(raw_invocation, bool)
        else None,
        resolution_id=(int(record.resolution_id) if isinstance(record, ResolutionRecord) else None),
        rule_effect_id=(
            int(record.rule_effect_id) if isinstance(record, RuleEffectRecord) else None
        ),
    )


def locate_event(document: TraceDocument, event: EventRecord) -> TraceLocator:
    return TraceLocator(
        game_id=document.game_id,
        seed=document.seed,
        seq=int(event.seq),
        event_id=int(event.id),
        invocation_id=None if event.invocation_id is None else int(event.invocation_id),
    )


def locate_decision(document: TraceDocument, decision: DecisionRecord) -> TraceLocator:
    return TraceLocator(
        game_id=document.game_id,
        seed=document.seed,
        seq=int(decision.seq),
        event_id=None if decision.event_id is None else int(decision.event_id),
        decision_id=int(decision.decision_id),
        invocation_id=None if decision.invocation_id is None else int(decision.invocation_id),
    )


def _status(document: TraceDocument) -> str:
    outcome = document.outcome if isinstance(document.outcome, dict) else {}
    raw = outcome.get("status")
    return raw if isinstance(raw, str) and raw.strip() else "unknown-record"


def trace_status(document: TraceDocument) -> str:
    """Return the self-reported trace status without promoting it to admission."""

    return _status(document)


def trace_scalar_metrics(document: TraceDocument) -> dict[str, dict[str, int]]:
    """Return flat, paired-comparable scalar facts for one saved trace.

    These counts are observed within the simulation horizon, not censored
    terminal endpoints or causal estimates. Failed traces produce zero resource
    facts through the same exclusion rules as the full report and must remain
    excluded by comparison callers.
    """

    if not isinstance(document, TraceDocument):
        msg = "trace scalar metrics need a TraceDocument"
        raise TypeError(msg)
    resources = _resource_metrics((document,))
    targeting = _targeting_and_response_metrics((document,))
    agency = _decision_agency_metrics((document,))
    complexity = _complexity_metrics((document,))["per_run"][0]
    moved_by_skill: Counter[str] = Counter()
    for transition in resources["card_moves"]["by_transition"]:
        moved_by_skill.update(transition["by_source_skill"])
    return {
        "resources": {
            "card_moves_total": int(resources["card_moves"]["total_moves"]),
            "cards_drawn_total": int(resources["draws"]["total_cards"]),
            "damage_total": int(
                sum(resources["health"]["damage_dealt_by_player"].values())
                + resources["health"]["unattributed_damage_total"]
            ),
            "damage_unattributed_total": int(resources["health"]["unattributed_damage_total"]),
            "healing_total": int(sum(resources["health"]["healed_by_target_player"].values())),
        },
        "targeting_and_responses": {
            "other_targets_total": int(targeting["target_selections"]["total_other_targets"]),
            "response_windows_total": int(targeting["responses"]["total_windows"]),
            "responses_accepted": int(targeting["responses"]["accepted"]),
            "responses_declined_or_not_taken": int(targeting["responses"]["declined_or_not_taken"]),
        },
        "decision_agency": {
            "decisions_total": int(agency["total_decisions"]),
            "decisions_rejected": int(agency["rejected"]),
            "visible_options_total": int(agency["option_space"]["total_visible_options"]),
        },
        "complexity": {
            "resolution_nodes": int(complexity["resolution_nodes"]),
            "events": int(complexity["events"]),
            "decisions": int(complexity["decisions"]),
            "resolutions": int(complexity["resolutions"]),
            "nested_resolutions": int(complexity["nested_resolutions"]),
            "max_resolution_depth": int(complexity["max_resolution_depth"]),
            "invocations": int(complexity["invocations"]),
            "rule_effect_records": int(complexity["rule_effect_records"]),
        },
        "cards_moved_by_source_skill": dict(sorted(moved_by_skill.items())),
        "cards_drawn_by_source_skill": {
            str(skill): int(count)
            for skill, count in sorted(resources["draws"]["by_source_skill"].items())
        },
        "damage_by_source_skill": {
            str(skill): int(amount)
            for skill, amount in sorted(resources["health"]["damage_dealt_by_source_skill"].items())
        },
        "healing_by_source_skill": {
            str(skill): int(amount)
            for skill, amount in sorted(resources["health"]["healed_by_source_skill"].items())
        },
    }


def _outcome(document: TraceDocument) -> Mapping[str, Any]:
    return document.outcome if isinstance(document.outcome, dict) else {}


def _victory(document: TraceDocument) -> Mapping[str, Any] | None:
    raw = _outcome(document).get("victory")
    return raw if isinstance(raw, dict) else None


def _draw(document: TraceDocument) -> Mapping[str, Any] | None:
    raw = _outcome(document).get("draw")
    return raw if isinstance(raw, dict) else None


def _winner_ids(document: TraceDocument) -> frozenset[int] | None:
    victory = _victory(document)
    if victory is None:
        return None
    raw = victory.get("winners")
    if not isinstance(raw, list):
        return None
    winners = {int(item) for item in raw if isinstance(item, int) and not isinstance(item, bool)}
    return frozenset(winners)


def _player_names(document: TraceDocument) -> dict[int, str]:
    names: dict[int, str] = {}
    players = document.initial_state.get("players")
    if isinstance(players, dict):
        for raw_id, raw in players.items():
            if not isinstance(raw_id, str) or not isinstance(raw, dict):
                continue
            try:
                player_id = int(raw_id)
            except ValueError:
                continue
            name = raw.get("name")
            names[player_id] = str(name) if name is not None else f"seat-{player_id}"
    if not names and isinstance(document.final_state, dict):
        players = document.final_state.get("players")
        if isinstance(players, dict):
            for raw_id, raw in players.items():
                if isinstance(raw_id, str) and isinstance(raw, dict):
                    try:
                        player_id = int(raw_id)
                    except ValueError:
                        continue
                    name = raw.get("name")
                    names[player_id] = str(name) if name is not None else f"seat-{player_id}"
    return names


def _player_general_ids(document: TraceDocument) -> dict[int, str]:
    """Prefer the public stable general id, falling back for legacy traces."""

    if document.scenario.get("select_generals") is True:
        ids = draft_evidence(document)["general_ids"]
        return {i: name for i, name in enumerate(ids or ["unknown-draft"] * 8, 1)}
    names = _player_names(document)
    general_ids = dict(names)
    assigned_ids = document.scenario.get("general_ids")
    if isinstance(assigned_ids, list):
        for seat, general_id in enumerate(assigned_ids, start=1):
            if isinstance(general_id, str) and general_id.strip():
                general_ids[seat] = general_id
    for state in (document.initial_state, document.final_state):
        if not isinstance(state, dict):
            continue
        players = state.get("players")
        if not isinstance(players, dict):
            continue
        for raw_id, raw in players.items():
            if not isinstance(raw_id, str) or not isinstance(raw, dict):
                continue
            try:
                player_id = int(raw_id)
            except ValueError:
                continue
            general_id = raw.get("general_id")
            if isinstance(general_id, str) and general_id.strip():
                general_ids[player_id] = general_id
    return general_ids


def _player_roles(document: TraceDocument) -> dict[int, str]:
    """Resolve final role per seat from explicit scenario or state snapshots."""

    roles: dict[int, str] = {}
    raw_scenario = document.scenario.get("roles")
    if isinstance(raw_scenario, dict):
        for raw_player, raw_role in raw_scenario.items():
            if isinstance(raw_player, str) and isinstance(raw_role, str):
                try:
                    roles[int(raw_player)] = raw_role
                except ValueError:
                    continue
    final_state = document.final_state
    if isinstance(final_state, dict):
        players = final_state.get("players")
        if isinstance(players, dict):
            for raw_player, raw in players.items():
                if not isinstance(raw_player, str) or not isinstance(raw, dict):
                    continue
                role = raw.get("role")
                if isinstance(role, str) and role.strip():
                    try:
                        roles[int(raw_player)] = role
                    except ValueError:
                        continue
    if roles:
        return roles
    # Fall back to recorded state patches (for example a trace without final_state).
    for record in document.records:
        if not isinstance(record, StateRecord):
            continue
        for operation in record.operations:
            if (
                isinstance(operation, SetValue)
                and len(operation.path) == 3
                and operation.path[0] == "players"
                and operation.path[2] == "role"
                and isinstance(operation.path[1], str)
                and isinstance(operation.value, str)
            ):
                try:
                    roles[int(operation.path[1])] = operation.value
                except ValueError:
                    continue
    return roles


def _wilson_interval(
    successes: int, total: int, *, z: float = 1.959963984540054
) -> list[float] | None:
    if total <= 0:
        return None
    rate = successes / total
    denominator = 1 + z * z / total
    center = (rate + z * z / (2 * total)) / denominator
    radius = z * math.sqrt(rate * (1 - rate) / total + z * z / (4 * total * total)) / denominator
    return [max(0.0, center - radius), min(1.0, center + radius)]


def _proportion_row(
    successes: int,
    total: int,
    *,
    censored_samples: int = 0,
    draw_samples: int = 0,
    baseline_rate: float | None = None,
) -> dict[str, Any]:
    win_rate = successes / total if total else None
    return {
        "wins": successes,
        "terminal_samples": total,
        "win_rate": win_rate,
        "marginal_win_rate": (
            None if win_rate is None or baseline_rate is None else win_rate - baseline_rate
        ),
        "wilson_95": _wilson_interval(successes, total),
        "censored_samples_excluded": censored_samples,
        "draw_samples_excluded": draw_samples,
    }


def _view_options(view: ChoiceView) -> Iterable[Any]:
    yield from view.options
    for child in view.children:
        yield from _view_options(child)


def _selected_handles(selection: Selection | None) -> set[str]:
    if selection is None:
        return set()
    handles: set[str] = set()
    if selection.handle is not None:
        handles.add(selection.handle)
    for item in selection.items:
        handles.update(_selected_handles(item))
    return handles


def _visible_option_count(view: ChoiceView) -> int:
    return len(view.options) + sum(_visible_option_count(child) for child in view.children)


def _typed_action(option: Any) -> Any | None:
    action = getattr(option, "action", None)
    if action is None:
        return None
    try:
        return action.typed()
    except ValueError:
        return None


def _decision_offers_skill(record: DecisionRecord, skill: str) -> bool:
    for option in record.view.options:
        action = _typed_action(option)
        if isinstance(action, UseActiveActionView) and action.skill == skill:
            return True
        if isinstance(action, UseCardActionView) and action.source_skill == skill:
            return True
        if (
            isinstance(action, CommitCardActionView)
            and action.virtual
            and action.source_skill == skill
        ):
            return True
    return False


def _card_targets(
    document: TraceDocument,
) -> tuple[Counter[tuple[int, int, str]], list[TraceLocator]]:
    counts: Counter[tuple[int, int, str]] = Counter()
    evidence: list[TraceLocator] = []
    for record in document.records:
        if not isinstance(record, DecisionRecord) or not record.accepted:
            continue
        selected_handles = _selected_handles(record.selected)
        if not selected_handles:
            continue
        chosen: list[Any] = []
        for option in _view_options(record.view):
            if option.handle not in selected_handles:
                continue
            action = _typed_action(option)
            if isinstance(action, UseCardActionView) and action.operation == "use":
                chosen.append(action)
        for action in chosen:
            targets = tuple(action.targets)
            if not targets:
                continue
            for target in targets:
                if target == action.user:
                    continue
                counts[(action.user, target, action.name)] += 1
            evidence.append(locate_decision(document, record))
    return counts, evidence


def _response_decisions(
    document: TraceDocument,
) -> tuple[
    Counter[str],
    int,
    int,
    list[TraceLocator],
    dict[int, Counter[str]],
]:
    """Count response windows whose options are structured response commits.

    A window is counted once per decision; it is accepted only when the selected
    handle resolves to a response ``CommitCardActionView``. Cancellation remains
    an explicit non-acceptance, not a rule failure.
    """

    purposes: Counter[str] = Counter()
    accepted = 0
    declined = 0
    evidence: list[TraceLocator] = []
    responders: dict[int, Counter[str]] = defaultdict(Counter)
    for record in document.records:
        if not isinstance(record, DecisionRecord):
            continue
        response_views: dict[str, CommitCardActionView] = {}
        for option in _view_options(record.view):
            action = _typed_action(option)
            if isinstance(action, CommitCardActionView) and action.purpose is not None:
                response_views[option.handle] = action
        if not response_views:
            continue
        responder = int(record.player)
        responder_counts = responders[responder]
        purposes["total_windows"] += 1
        responder_counts["total_windows"] += 1
        for action in response_views.values():
            purposes[f"offered:{action.purpose}"] += 1
            responder_counts[f"offered:{action.purpose}"] += 1
        handles = _selected_handles(record.selected)
        chosen = next((response_views[h] for h in handles if h in response_views), None)
        if record.accepted and chosen is not None:
            accepted += 1
            purposes[f"accepted:{chosen.purpose}"] += 1
            responder_counts["accepted"] += 1
            responder_counts[f"accepted:{chosen.purpose}"] += 1
            evidence.append(locate_decision(document, record))
        else:
            declined += 1
            purposes["declined_or_not_taken"] += 1
            responder_counts["declined_or_not_taken"] += 1
    return purposes, accepted, declined, evidence, responders


def _state_totals(
    document: TraceDocument,
) -> tuple[Counter[int], Counter[int], Counter[int], Counter[int]]:
    """Track observed per-player health/max-health deltas and alive transitions."""

    initial = document.initial_state.get("players")
    current: dict[int, dict[str, Any]] = {}
    if isinstance(initial, dict):
        for raw_id, raw in initial.items():
            if not isinstance(raw_id, str) or not isinstance(raw, dict):
                continue
            try:
                player_id = int(raw_id)
            except ValueError:
                continue
            current[player_id] = {
                "health": raw.get("health"),
                "max_health": raw.get("max_health"),
                "alive": raw.get("alive"),
            }
    health_delta: Counter[int] = Counter()
    max_delta: Counter[int] = Counter()
    deaths: Counter[int] = Counter()
    role_changes: Counter[int] = Counter()
    for record in document.records:
        if not isinstance(record, StateRecord):
            continue
        for operation in record.operations:
            if not isinstance(operation, SetValue) or len(operation.path) != 3:
                continue
            kind, raw_player, field = operation.path
            if kind != "players" or not isinstance(raw_player, str) or not isinstance(field, str):
                continue
            try:
                player_id = int(raw_player)
            except ValueError:
                continue
            previous = current.setdefault(
                player_id, {"health": None, "max_health": None, "alive": None}
            ).get(field)
            value = operation.value
            if field == "health" and isinstance(value, int) and isinstance(previous, int):
                health_delta[player_id] += value - previous
            elif field == "max_health" and isinstance(value, int) and isinstance(previous, int):
                max_delta[player_id] += value - previous
            elif field == "alive" and previous is True and value is False:
                deaths[player_id] += 1
            elif field == "role" and value != previous:
                role_changes[player_id] += 1
            current[player_id][field] = value
    return health_delta, max_delta, deaths, role_changes


def _funnel_rate(
    values: Mapping[str, int],
    modes: Mapping[str, int],
    numerator_name: str,
    denominator_name: str,
    *,
    mode_requirement: str | None = None,
) -> dict[str, Any]:
    numerator = values.get(numerator_name, 0)
    denominator = values.get(denominator_name, 0)
    single_mode = next(iter(modes)) if len(modes) == 1 else None
    unavailable_reason: str | None = None
    if not modes:
        unavailable_reason = "skill_observations_unavailable"
    elif mode_requirement is not None and single_mode != mode_requirement:
        unavailable_reason = (
            "mixed_skill_modes" if len(modes) > 1 else f"requires_uniform_{mode_requirement}_mode"
        )
    elif denominator <= 0:
        unavailable_reason = f"zero_{denominator_name}"
    return {
        "numerator": numerator_name,
        "denominator": denominator_name,
        "numerator_value": numerator,
        "denominator_value": denominator,
        "value": None if unavailable_reason is not None else numerator / denominator,
        "unavailable_reason": unavailable_reason,
    }


def _format_funnel_rate(item: Mapping[str, Any]) -> str:
    if item["value"] is None:
        return f"不可用（{item['unavailable_reason']}）"
    return (
        f"{item['numerator_value']}/{item['denominator_value']}"
        f"={item['value']:.3f}（{item['numerator']}/{item['denominator']}）"
    )


def _aggregate_skill_metrics(
    documents: Sequence[TraceDocument],
    diagnostics: Mapping[str, TraceDiagnostic],
    *,
    expected_skills: Mapping[str, SkillMode] | None,
) -> dict[str, Any]:
    skill_names: set[str] = set(expected_skills or {})
    for diagnostic in diagnostics.values():
        skill_names.update(item.skill for item in diagnostic.skills)
    result: dict[str, Any] = {}
    for skill in sorted(skill_names):
        funnel_values: dict[str, int] = defaultdict(int)
        observed_runs: dict[str, int] = defaultdict(int)
        unavailable_modes: dict[str, int] = defaultdict(int)
        missing: Counter[str] = Counter()
        modes: Counter[str] = Counter()
        statuses: Counter[str] = Counter()
        effects: dict[str, int] = defaultdict(int)
        anomalies: list[dict[str, Any]] = []
        evidence: dict[str, list[TraceLocator]] = defaultdict(list)
        opportunity_definition: str | None = None
        stage_categories = {
            "opportunity": "opportunities",
            "started": "started",
            "committed": "committed",
            "declined": "declined",
            "completed": "completed",
            "failed": "failed",
        }
        for document in documents:
            diagnostic = diagnostics[document.game_id]
            if diagnostic.metrics_status != "observed":
                continue
            skill_diag = next((item for item in diagnostic.skills if item.skill == skill), None)
            if skill_diag is None:
                unavailable_modes["not_observed"] += 1
                continue
            statuses[_status(document)] += 1
            modes[skill_diag.mode] += 1
            if skill_diag.mode == "unknown":
                unavailable_modes["unknown_mode"] += 1
            values = {
                "opportunities": skill_diag.opportunities,
                "offer_decisions": skill_diag.offer_decisions,
                "conversion_offer_decisions": skill_diag.conversion_offer_decisions,
                "conversion_actions_offered": skill_diag.conversion_actions_offered,
                "virtual_card_commits": skill_diag.virtual_card_commits,
                "committed": skill_diag.committed,
                "declined": skill_diag.declined,
                "started": skill_diag.started,
                "completed": skill_diag.completed,
                "failed": skill_diag.failed,
                "decision_rejections": skill_diag.decision_rejections,
                "rule_effects_applied": skill_diag.rule_effects_applied,
                "rule_effects_revoked": skill_diag.rule_effects_revoked,
                "rule_effects_active_at_end": skill_diag.rule_effects_active_at_end,
            }
            for name, value in values.items():
                if isinstance(value, int) and not isinstance(value, bool):
                    funnel_values[name] += value
                    observed_runs[name] += 1
                else:
                    unavailable_modes[f"{name}:unavailable"] += 1
            for name, value in (
                ("cards_moved_to_discard", skill_diag.cards_moved_to_discard),
                ("cards_drawn", skill_diag.cards_drawn),
                ("heal_events", skill_diag.heal_events),
                ("health_recovered", skill_diag.health_recovered),
                ("health_gained", skill_diag.health_gained),
                ("health_lost", skill_diag.health_lost),
                ("max_health_gained", skill_diag.max_health_gained),
                ("max_health_lost", skill_diag.max_health_lost),
            ):
                effects[name] += value
                observed_runs[f"effect:{name}"] += 1
            if skill_diag.opportunity_definition is not None:
                opportunity_definition = skill_diag.opportunity_definition
            for item in skill_diag.missing_observations:
                missing[item] += 1
            failed_locators: dict[int, TraceLocator] = {}
            for record in document.records:
                if isinstance(record, InvocationRecord) and str(record.skill) == skill:
                    category = stage_categories.get(record.status)
                    if category is not None:
                        locator = locate_record(document, record)
                        if record.status == "failed":
                            failed_locators[int(record.invocation_id)] = locator
                        if len(evidence[category]) < 12:
                            evidence[category].append(locator)
                elif isinstance(record, DecisionRecord):
                    locator = locate_decision(document, record)
                    if (
                        record.source_skill is not None
                        and str(record.source_skill) == skill
                        and len(evidence["decisions"]) < 12
                    ):
                        evidence["decisions"].append(locator)
                    if _decision_offers_skill(record, skill) and len(evidence["offers"]) < 12:
                        evidence["offers"].append(locator)
                elif (
                    isinstance(record, EventRecord)
                    and record.source_skill is not None
                    and str(record.source_skill) == skill
                ):
                    locator = locate_event(document, record)
                    if len(evidence["events"]) < 12:
                        evidence["events"].append(locator)
                elif isinstance(record, RuleEffectRecord) and _rule_effect_belongs_to_skill(
                    record.source, skill
                ):
                    locator = locate_record(document, record)
                    if len(evidence["rule_effects"]) < 12:
                        evidence["rule_effects"].append(locator)
            for invocation in skill_diag.invocations:
                for status in invocation.statuses:
                    if status == "failed":
                        locator = failed_locators.get(int(invocation.invocation_id))
                        anomalies.append(
                            {
                                "game_id": document.game_id,
                                "seed": document.seed,
                                "kind": "failed_invocation",
                                "invocation_id": invocation.invocation_id,
                                "owner": invocation.owner,
                                "statuses": list(invocation.statuses),
                                "locator": None if locator is None else locator.to_dict(),
                            }
                        )
        result[skill] = {
            "mode_observations": dict(sorted(modes.items())),
            "status_observations": dict(sorted(statuses.items())),
            "opportunity_definition": opportunity_definition,
            "funnel": {
                name: {
                    "value": funnel_values.get(name, 0),
                    "observed_runs": observed_runs.get(name, 0),
                }
                for name in (
                    "opportunities",
                    "offer_decisions",
                    "conversion_offer_decisions",
                    "conversion_actions_offered",
                    "virtual_card_commits",
                    "committed",
                    "declined",
                    "started",
                    "completed",
                    "failed",
                    "decision_rejections",
                )
            },
            "rule_effects": {
                "applied": funnel_values.get("rule_effects_applied", 0),
                "revoked": funnel_values.get("rule_effects_revoked", 0),
                "active_at_end": funnel_values.get("rule_effects_active_at_end", 0),
            },
            "funnel_rates": {
                "definition": (
                    "descriptive trace-count ratios with explicit numerators and denominators; "
                    "not causal effect estimates or design judgments"
                ),
                "trigger_decision_commit": _funnel_rate(
                    funnel_values,
                    modes,
                    "committed",
                    "opportunities",
                    mode_requirement="trigger",
                ),
                "trigger_decision_decline": _funnel_rate(
                    funnel_values,
                    modes,
                    "declined",
                    "opportunities",
                    mode_requirement="trigger",
                ),
                "active_offer_selection": _funnel_rate(
                    funnel_values,
                    modes,
                    "committed",
                    "offer_decisions",
                    mode_requirement="active",
                ),
                "handler_completion": _funnel_rate(funnel_values, modes, "completed", "started"),
                "handler_failure": _funnel_rate(funnel_values, modes, "failed", "started"),
            },
            "direct_effects": dict(sorted(effects.items())),
            "missing_observations": dict(sorted(missing.items())),
            "unavailable_observations": dict(sorted(unavailable_modes.items())),
            "failed_invocations": anomalies,
            "evidence": {
                category: [locator.to_dict() for locator in evidence.get(category, ())]
                for category in (
                    "opportunities",
                    "offers",
                    "started",
                    "committed",
                    "declined",
                    "completed",
                    "failed",
                    "decisions",
                    "events",
                    "rule_effects",
                )
            },
        }
    return result


def _resource_metrics(
    documents: Sequence[TraceDocument],
) -> dict[str, Any]:
    included = tuple(document for document in documents if _status(document) in _SUCCESS_STATUSES)
    transitions: Counter[tuple[str, str]] = Counter()
    by_skill: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    by_actor: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    by_reason: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    move_sources: Counter[str] = Counter()
    move_reasons: Counter[str] = Counter()
    evidence: dict[tuple[str, str], list[TraceLocator]] = defaultdict(list)
    per_player: dict[int, Counter[str]] = defaultdict(Counter)
    draws: Counter[int] = Counter()
    draw_events: Counter[int] = Counter()
    draws_by_skill: Counter[str] = Counter()
    draw_evidence: list[TraceLocator] = []
    damage_dealt: Counter[int] = Counter()
    damage_taken: Counter[int] = Counter()
    damage_by_skill: Counter[str] = Counter()
    unattributed_damage = 0
    heal_events_by_source: Counter[int] = Counter()
    heal_events_by_target: Counter[int] = Counter()
    healed_by_source: Counter[int] = Counter()
    healed_by_target: Counter[int] = Counter()
    healed_by_skill: Counter[str] = Counter()
    damage_evidence: list[TraceLocator] = []
    heal_evidence: list[TraceLocator] = []
    for document in included:
        for record in document.records:
            if isinstance(record, EventRecord):
                payload = record.payload
                if record.timing == "cards_moved":
                    moves = payload.get("moves")
                    if not isinstance(moves, list):
                        continue
                    for move in moves:
                        if not isinstance(move, dict):
                            continue
                        from_kind = str(move.get("from_kind", "unknown"))
                        to_kind = str(move.get("to_kind", "unknown"))
                        key = (from_kind, to_kind)
                        transitions[key] += 1
                        by_skill[key][
                            "unattributed"
                            if record.source_skill is None
                            else str(record.source_skill)
                        ] += 1
                        actor_key = (
                            "unattributed" if record.actor is None else str(int(record.actor))
                        )
                        by_actor[key][actor_key] += 1
                        move_sources[actor_key] += 1
                        raw_reason = payload.get("reason")
                        reason_key = (
                            str(raw_reason)
                            if isinstance(raw_reason, str) and raw_reason.strip()
                            else "unattributed"
                        )
                        by_reason[key][reason_key] += 1
                        move_reasons[reason_key] += 1
                        if len(evidence[key]) < 3:
                            evidence[key].append(locate_event(document, record))
                        from_owner = move.get("from_owner")
                        to_owner = move.get("to_owner")
                        if isinstance(from_owner, int) and not isinstance(from_owner, bool):
                            per_player[from_owner][f"lost_{from_kind}"] += 1
                        if isinstance(to_owner, int) and not isinstance(to_owner, bool):
                            per_player[to_owner][f"gained_{to_kind}"] += 1
                elif record.timing == "cards_drawn":
                    player = payload.get("player")
                    count = payload.get("count")
                    if (
                        isinstance(player, int)
                        and not isinstance(player, bool)
                        and isinstance(count, int)
                        and not isinstance(count, bool)
                    ):
                        draws[player] += count
                        draw_events[player] += 1
                        draws_by_skill[
                            "unattributed"
                            if record.source_skill is None
                            else str(record.source_skill)
                        ] += count
                        if len(draw_evidence) < 5:
                            draw_evidence.append(locate_event(document, record))
                elif record.timing == "damage.after":
                    source = payload.get("source")
                    target = payload.get("target")
                    amount = payload.get("amount")
                    if isinstance(amount, int) and not isinstance(amount, bool):
                        if isinstance(source, int) and not isinstance(source, bool):
                            damage_dealt[source] += amount
                        else:
                            unattributed_damage += amount
                        if isinstance(target, int) and not isinstance(target, bool):
                            damage_taken[target] += amount
                        damage_by_skill[
                            "unattributed"
                            if record.source_skill is None
                            else str(record.source_skill)
                        ] += amount
                        if len(damage_evidence) < 5:
                            damage_evidence.append(locate_event(document, record))
                elif record.timing == "healed":
                    target = payload.get("target")
                    recovered = payload.get("recovered")
                    if (
                        isinstance(target, int)
                        and not isinstance(target, bool)
                        and isinstance(recovered, int)
                        and not isinstance(recovered, bool)
                    ):
                        healed_by_target[target] += recovered
                        heal_events_by_target[target] += 1
                        if record.actor is not None:
                            source = int(record.actor)
                            healed_by_source[source] += recovered
                            heal_events_by_source[source] += 1
                        healed_by_skill[
                            "unattributed"
                            if record.source_skill is None
                            else str(record.source_skill)
                        ] += recovered
                        if len(heal_evidence) < 5:
                            heal_evidence.append(locate_event(document, record))
    health_delta: Counter[int] = Counter()
    max_delta: Counter[int] = Counter()
    deaths: Counter[int] = Counter()
    role_changes: Counter[int] = Counter()
    for document in included:
        h, m, d, r = _state_totals(document)
        health_delta.update(h)
        max_delta.update(m)
        deaths.update(d)
        role_changes.update(r)
    return {
        "included_status_counts": dict(
            sorted(Counter(_status(document) for document in included).items())
        ),
        "scope_note": (
            "observed event and resource facts across analyzed terminal and capped "
            "runs; failed runs are excluded and capped endpoints remain censored. "
            "healed_by_player/heal_events_by_player remain target-received aliases; use "
            "healed_by_target_player/healed_by_source_player for explicit attribution."
        ),
        "card_moves": {
            "total_moves": sum(transitions.values()),
            "by_transition": [
                {
                    "from_zone": key[0],
                    "to_zone": key[1],
                    "count": count,
                    "by_source_skill": dict(sorted(by_skill[key].items())),
                    "by_source_actor": dict(sorted(by_actor[key].items())),
                    "by_reason": dict(sorted(by_reason[key].items())),
                    "evidence": [item.to_dict() for item in evidence[key]],
                }
                for key, count in sorted(transitions.items())
            ],
            "recycle_moves": transitions.get(("discard", "deck"), 0),
            "by_source_actor": dict(sorted(move_sources.items())),
            "by_reason": dict(sorted(move_reasons.items())),
            "by_player": {
                str(player): dict(sorted(counts.items()))
                for player, counts in sorted(per_player.items())
            },
        },
        "draws": {
            "total_cards": sum(draws.values()),
            "total_events": sum(draw_events.values()),
            "by_player": {str(player): draws[player] for player in sorted(draws)},
            "by_source_skill": dict(sorted(draws_by_skill.items())),
            "events_by_player": {
                str(player): draw_events[player] for player in sorted(draw_events)
            },
            "evidence": [item.to_dict() for item in draw_evidence],
        },
        "health": {
            "damage_dealt_by_player": {
                str(player): damage_dealt[player] for player in sorted(damage_dealt)
            },
            "damage_taken_by_player": {
                str(player): damage_taken[player] for player in sorted(damage_taken)
            },
            "damage_dealt_by_source_skill": dict(sorted(damage_by_skill.items())),
            "unattributed_damage_total": unattributed_damage,
            "healed_by_source_player": {
                str(player): healed_by_source[player] for player in sorted(healed_by_source)
            },
            "heal_events_by_source_player": {
                str(player): heal_events_by_source[player]
                for player in sorted(heal_events_by_source)
            },
            "healed_by_target_player": {
                str(player): healed_by_target[player] for player in sorted(healed_by_target)
            },
            "heal_events_by_target_player": {
                str(player): heal_events_by_target[player]
                for player in sorted(heal_events_by_target)
            },
            "healed_by_source_skill": dict(sorted(healed_by_skill.items())),
            # Backward-compatible alias: historical reports named the target
            # totals as "by_player". New readers should use the explicit fields.
            "healed_by_player": {
                str(player): healed_by_target[player] for player in sorted(healed_by_target)
            },
            "heal_events_by_player": {
                str(player): heal_events_by_target[player]
                for player in sorted(heal_events_by_target)
            },
            "observed_health_delta_by_player": {
                str(player): health_delta[player] for player in sorted(health_delta)
            },
            "observed_max_health_delta_by_player": {
                str(player): max_delta[player] for player in sorted(max_delta)
            },
            "death_count_by_player": {str(player): deaths[player] for player in sorted(deaths)},
            "role_change_count_by_player": {
                str(player): role_changes[player] for player in sorted(role_changes)
            },
            "evidence": [item.to_dict() for item in damage_evidence],
            "heal_evidence": [item.to_dict() for item in heal_evidence],
        },
    }


def _targeting_and_response_metrics(
    documents: Sequence[TraceDocument],
) -> dict[str, Any]:
    included = tuple(document for document in documents if _status(document) in _SUCCESS_STATUSES)
    target_counts: Counter[tuple[int, int, str]] = Counter()
    targeted_total: Counter[int] = Counter()
    target_evidence: list[TraceLocator] = []
    purposes: Counter[str] = Counter()
    accepted_responses = 0
    declined_responses = 0
    response_evidence: list[TraceLocator] = []
    responders: dict[int, Counter[str]] = defaultdict(Counter)
    for document in included:
        counts, evidence = _card_targets(document)
        target_counts.update(counts)
        target_evidence.extend(evidence[:3])
        for (chooser, target, _name), count in counts.items():
            del chooser
            targeted_total[target] += count
        purpose_counts, accepted, declined, resp_evidence, per_responder = _response_decisions(
            document
        )
        purposes.update(purpose_counts)
        accepted_responses += accepted
        declined_responses += declined
        response_evidence.extend(resp_evidence[:3])
        for player, counts in per_responder.items():
            responders[player].update(counts)
    total_other_targets = sum(targeted_total.values())
    taunt_share = (
        {
            str(player): (
                targeted_total[player] / total_other_targets if total_other_targets else None
            )
            for player in sorted(targeted_total)
        }
        if total_other_targets
        else {}
    )
    windows = purposes.get("total_windows", 0)
    responder_rows: dict[str, Any] = {}
    for player, counts in sorted(responders.items()):
        responder_accepted = counts["accepted"]
        responder_declined = counts["declined_or_not_taken"]
        responder_rows[str(player)] = {
            "total_windows": counts["total_windows"],
            "accepted": responder_accepted,
            "declined_or_not_taken": responder_declined,
            "accepted_rate": (
                responder_accepted / (responder_accepted + responder_declined)
                if responder_accepted + responder_declined
                else None
            ),
            "breakdown": {
                key: value
                for key, value in sorted(counts.items())
                if key not in {"total_windows", "accepted", "declined_or_not_taken"}
            },
        }
    return {
        "included_status_counts": dict(
            sorted(Counter(_status(document) for document in included).items())
        ),
        "scope_note": (
            "observed target and response decisions across analyzed terminal and "
            "capped runs; failed runs are excluded and descriptive proxies are not design verdicts"
        ),
        "target_selections": {
            "total_other_targets": total_other_targets,
            "times_targeted_by_other": {
                str(player): targeted_total[player] for player in sorted(targeted_total)
            },
            "taunt_target_share": taunt_share,
            "selection_counts": [
                {
                    "chooser": chooser,
                    "target": target,
                    "card_name": name,
                    "count": count,
                }
                for (chooser, target, name), count in sorted(target_counts.items())
            ],
            "evidence": [item.to_dict() for item in target_evidence[:12]],
        },
        "responses": {
            "total_windows": windows,
            "accepted": accepted_responses,
            "declined_or_not_taken": declined_responses,
            "accepted_rate": accepted_responses / (accepted_responses + declined_responses)
            if accepted_responses + declined_responses
            else None,
            "breakdown": dict(sorted(purposes.items())),
            "responders": responder_rows,
            "evidence": [item.to_dict() for item in response_evidence[:12]],
        },
    }


def _complexity_metrics(
    documents: Sequence[TraceDocument],
) -> dict[str, Any]:
    per_run: list[dict[str, Any]] = []
    aggregates: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for document in documents:
        open_resolutions: list[ResolutionId] = []
        max_depth = 0
        nested_resolutions = 0
        resolution_nodes = 0
        resolution_node_kinds: Counter[str] = Counter()
        for record in document.records:
            if not isinstance(record, ResolutionRecord):
                continue
            if record.action == "opened":
                resolution_nodes += 1
                resolution_node_kinds[record.frame_kind] += 1
                if record.parent is not None:
                    nested_resolutions += 1
                open_resolutions.append(record.resolution_id)
                max_depth = max(max_depth, len(open_resolutions))
            elif open_resolutions and open_resolutions[-1] == record.resolution_id:
                open_resolutions.pop()
        outcome = _outcome(document)
        row = {
            "game_id": document.game_id,
            "seed": document.seed,
            "status": _status(document),
            "records": len(document.records),
            "events": sum(1 for item in document.records if isinstance(item, EventRecord)),
            "decisions": len(document.decisions),
            "chances": len(document.chances),
            "state_records": sum(1 for item in document.records if isinstance(item, StateRecord)),
            "resolutions": sum(
                1 for item in document.records if isinstance(item, ResolutionRecord)
            ),
            "resolution_nodes": resolution_nodes,
            "resolution_node_kinds": dict(sorted(resolution_node_kinds.items())),
            "nested_resolutions": nested_resolutions,
            "max_resolution_depth": max_depth,
            "invocations": sum(
                1 for item in document.records if isinstance(item, InvocationRecord)
            ),
            "rule_effect_records": sum(
                1 for item in document.records if isinstance(item, RuleEffectRecord)
            ),
            "phases_played": outcome.get("phases_played"),
            "turns_started": outcome.get("turns_started"),
            "actions_taken": outcome.get("actions_taken"),
            "wall_time_available": False,
        }
        per_run.append(row)
        for key in (
            "records",
            "events",
            "decisions",
            "chances",
            "state_records",
            "resolutions",
            "resolution_nodes",
            "nested_resolutions",
            "max_resolution_depth",
            "invocations",
            "rule_effect_records",
        ):
            raw_value = row.get(key)
            if isinstance(raw_value, (int, float)) and not isinstance(raw_value, bool):
                aggregates[row["status"]][key].append(float(raw_value))
    summary_by_status = {
        status: {
            key: {
                "mean": sum(values) / len(values) if values else None,
                "max": max(values) if values else None,
                "median": sorted(values)[len(values) // 2] if values else None,
            }
            for key, values in sorted(metrics.items())
        }
        for status, metrics in sorted(aggregates.items())
    }
    analyzed_series: dict[str, list[float]] = {
        key: []
        for key in (
            "records",
            "events",
            "decisions",
            "chances",
            "state_records",
            "resolutions",
            "resolution_nodes",
            "nested_resolutions",
            "max_resolution_depth",
            "invocations",
            "rule_effect_records",
        )
    }
    for row in per_run:
        if row["status"] not in _SUCCESS_STATUSES:
            continue
        for key, series in analyzed_series.items():
            raw_value = row.get(key)
            if isinstance(raw_value, (int, float)) and not isinstance(raw_value, bool):
                series.append(float(raw_value))
    analyzed = {
        key: {
            "mean": sum(values) / len(values) if values else None,
            "max": max(values) if values else None,
            "median": sorted(values)[len(values) // 2] if values else None,
        }
        for key, values in sorted(analyzed_series.items())
    }
    return {
        "per_run": per_run,
        "aggregate": analyzed,
        "aggregate_by_status": summary_by_status,
        "metric_scope": {
            "semantic_execution": {
                "resolution_nodes": (
                    "opened unconditional rule settlement frames; independent of whether a "
                    "no-op trigger listener is installed"
                ),
                "resolution_node_kinds": (
                    "opened semantic frames by frame_kind (card_use, card_effect, damage, "
                    "dying, death, recovery, judgment, ...)"
                ),
            },
            "dispatch_and_interaction": {
                "events": (
                    "recorded EventRecords including sparse timing windows that are dispatched "
                    "only while a matching listener is installed; compare only with identical "
                    "instrumentation or use as dispatch-volume diagnostics"
                ),
                "invocations": (
                    "recorded skill activation lifecycle records; varies with installed skills "
                    "and dispatched observation windows"
                ),
            },
            "decision_load": {
                "decisions": "actual requested choices; a no-effect observer should not add any",
            },
            "trace_volume": {
                "records": "total saved trace records",
                "state_records": "structured state patches",
                "chances": "recorded random draws",
                "resolutions": "opened plus closed resolution records",
                "nested_resolutions": "opened resolution frames below another frame",
                "max_resolution_depth": "maximum simultaneously open resolution frames",
                "rule_effect_records": "persistent rule-effect apply/revoke records",
            },
        },
        "timing": {
            "wall_time_available": False,
            "reason": "semantic traces do not record implementation-dependent wall-clock time",
        },
    }


def _win_rate_metrics(documents: Sequence[TraceDocument]) -> dict[str, Any]:
    by_role: dict[str, Counter[str]] = defaultdict(Counter)
    by_seat: dict[str, Counter[str]] = defaultdict(Counter)
    by_general: dict[str, Counter[str]] = defaultdict(Counter)
    status_counts = Counter(_status(document) for document in documents)
    for document in documents:
        status = _status(document)
        general_ids = _player_general_ids(document)
        roles = _player_roles(document)
        if status not in _SUCCESS_STATUSES:
            continue
        winners = _winner_ids(document) if status in _TERMINAL_STATUSES else None
        for seat in sorted(roles):
            role = roles[seat]
            general = general_ids.get(seat, f"seat-{seat}")
            if status in _TERMINAL_STATUSES:
                if winners is None:
                    if _draw(document) is not None:
                        by_role[role]["draw"] += 1
                        by_seat[str(seat)]["draw"] += 1
                        by_general[general]["draw"] += 1
                    continue
                win = int(seat in winners)
                bucket = "terminal"
            else:
                win = 0
                bucket = "capped"
            by_role[role][bucket] += 1
            by_seat[str(seat)][bucket] += 1
            by_general[general][bucket] += 1
            if bucket == "terminal":
                by_role[role]["wins"] += win
                by_seat[str(seat)]["wins"] += win
                by_general[general]["wins"] += win

    pooled_seat_wins = sum(counts["wins"] for counts in by_seat.values())
    pooled_seat_samples = sum(counts["terminal"] for counts in by_seat.values())
    pooled_seat_rate = pooled_seat_wins / pooled_seat_samples if pooled_seat_samples else None

    def rows(counter_map: dict[str, Counter[str]]) -> dict[str, Any]:
        return {
            key: _proportion_row(
                counts["wins"],
                counts["terminal"],
                censored_samples=counts["capped"],
                draw_samples=counts["draw"],
                baseline_rate=pooled_seat_rate,
            )
            for key, counts in sorted(counter_map.items())
        }

    return {
        "status_counts": dict(sorted(status_counts.items())),
        "draw_samples": sum(
            1
            for document in documents
            if _status(document) in _TERMINAL_STATUSES and _draw(document) is not None
        ),
        "by_role": rows(by_role),
        "by_seat": rows(by_seat),
        "by_general": rows(by_general),
        "marginal_baseline": {
            "pooled_seat_wins": pooled_seat_wins,
            "pooled_seat_terminal_samples": pooled_seat_samples,
            "win_rate": pooled_seat_rate,
            "definition": (
                "pooled seat-level win rate across decisive terminal runs; each seat in a "
                "decisive terminal run contributes one win or loss observation"
            ),
        },
        "win_rate_basis": (
            "decisive terminal identity runs only; victory.winners includes winning "
            "side seats and draw terminals are excluded separately"
        ),
        "censored_policy": (
            "capped, failed and draw-terminal runs are excluded from win-rate denominators"
        ),
    }


def _decision_agency_metrics(documents: Sequence[TraceDocument]) -> dict[str, Any]:
    """Summarize observed decision participation and rejections without inferring intent."""

    included = tuple(document for document in documents if _status(document) in _SUCCESS_STATUSES)
    by_player: dict[int, Counter[str]] = defaultdict(Counter)
    by_player_context: dict[int, Counter[str]] = defaultdict(Counter)
    by_context: dict[str, Counter[str]] = defaultdict(Counter)
    options_by_context: dict[str, list[int]] = defaultdict(list)
    options_by_kind: dict[str, list[int]] = defaultdict(list)
    rejected_reasons: Counter[str] = Counter()
    rejected_examples: list[dict[str, Any]] = []
    for document in included:
        for record in document.decisions:
            if not isinstance(record, DecisionRecord):
                continue
            bucket = "accepted" if record.accepted else "rejected"
            player = int(record.player)
            by_player[player]["total"] += 1
            by_player[player][bucket] += 1
            by_player_context[player][record.context] += 1
            by_context[record.context]["total"] += 1
            by_context[record.context][bucket] += 1
            visible_options = _visible_option_count(record.view)
            options_by_context[record.context].append(visible_options)
            options_by_kind[record.view.kind].append(visible_options)
            if not record.accepted:
                rejected_reasons[record.rejection_reason or "unspecified"] += 1
                if len(rejected_examples) < 5:
                    rejected_examples.append(
                        {
                            "game_id": document.game_id,
                            "seed": document.seed,
                            "status": _status(document),
                            "player": player,
                            "context": record.context,
                            "reason": record.rejection_reason,
                            "locator": locate_decision(document, record).to_dict(),
                        }
                    )
    total = sum(counts["total"] for counts in by_player.values())
    accepted = sum(counts["accepted"] for counts in by_player.values())
    rejected = sum(counts["rejected"] for counts in by_player.values())
    option_total = sum(sum(values) for values in options_by_context.values())
    all_options = [value for values in options_by_context.values() for value in values]

    def option_stats(values: Sequence[int]) -> dict[str, Any]:
        return {
            "decisions": len(values),
            "total_visible_options": sum(values),
            "mean_visible_options": sum(values) / len(values) if values else None,
            "max_visible_options": max(values) if values else None,
            "min_visible_options": min(values) if values else None,
        }

    return {
        "included_status_counts": dict(
            sorted(Counter(_status(document) for document in included).items())
        ),
        "total_decisions": total,
        "accepted": accepted,
        "rejected": rejected,
        "accept_rate": accepted / total if total else None,
        "by_player": {
            str(player): {
                "total": counts["total"],
                "accepted": counts["accepted"],
                "rejected": counts["rejected"],
                "accept_rate": (counts["accepted"] / counts["total"] if counts["total"] else None),
                "by_context": dict(sorted(by_player_context[player].items())),
            }
            for player, counts in sorted(by_player.items())
        },
        "by_context": {
            context: {
                "total": counts["total"],
                "accepted": counts["accepted"],
                "rejected": counts["rejected"],
                "accept_rate": counts["accepted"] / counts["total"] if counts["total"] else None,
            }
            for context, counts in sorted(by_context.items())
        },
        "rejected_reasons": dict(sorted(rejected_reasons.items())),
        "rejected_examples": rejected_examples,
        "option_space": {
            "total_visible_options": option_total,
            "mean_visible_options": option_total / len(all_options) if all_options else None,
            "max_visible_options": max(all_options) if all_options else None,
            "by_context": {
                context: option_stats(values)
                for context, values in sorted(options_by_context.items())
            },
            "by_choice_kind": {
                kind: option_stats(values) for kind, values in sorted(options_by_kind.items())
            },
            "scope_note": (
                "counts visible OptionView handles recursively, including nested optional "
                "or product choices; it is an offer-space proxy, not a ruleset action count"
            ),
        },
        "scope_note": (
            "observed decision opportunities across analyzed terminal and capped "
            "runs; failed traces are excluded and reported in anomalies; rejection counts are "
            "policy outcomes, not rule facts"
        ),
    }


def _survival_metrics(documents: Sequence[TraceDocument]) -> dict[str, Any]:
    terminal_alive: dict[str, Counter[str]] = defaultdict(Counter)
    capped_alive: dict[str, Counter[str]] = defaultdict(Counter)
    deaths: Counter[str] = Counter()
    for document in documents:
        status = _status(document)
        general_ids = _player_general_ids(document)
        alive = _outcome(document).get("alive")
        alive_ids = (
            {int(item) for item in alive if isinstance(item, int) and not isinstance(item, bool)}
            if isinstance(alive, list)
            else None
        )
        if status in _SUCCESS_STATUSES:
            _health, _max, death_delta, _roles = _state_totals(document)
            for seat, count in death_delta.items():
                deaths[general_ids.get(seat, str(seat))] += count
        if alive_ids is None or status not in _SUCCESS_STATUSES:
            continue
        for seat in set(general_ids) | alive_ids:
            general = general_ids.get(seat, str(seat))
            bucket = (
                terminal_alive[general] if status in _TERMINAL_STATUSES else capped_alive[general]
            )
            bucket["samples"] += 1
            bucket["alive"] += int(seat in alive_ids)

    def rows(counter_map: dict[str, Counter[str]]) -> dict[str, Any]:
        return {
            key: {
                "alive_samples": counts["samples"],
                "alive": counts["alive"],
                "alive_rate": counts["alive"] / counts["samples"] if counts["samples"] else None,
            }
            for key, counts in sorted(counter_map.items())
        }

    return {
        "terminal_alive_by_general": rows(terminal_alive),
        "capped_final_alive_by_general": rows(capped_alive),
        "death_count_by_general": dict(sorted(deaths.items())),
        "censored_note": (
            "capped final alive rates are censored endpoints and not terminal survival"
        ),
    }


def _nonnegative_int(value: Any) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return None


def _termination_metrics(documents: Sequence[TraceDocument]) -> dict[str, Any]:
    """Describe observed stop reasons and capped cutoff tails without replaying.

    A cutoff tail is purely descriptive: phases recorded after the last
    completed interaction event in a fixed explicit whitelist. It is not a
    verdict that a strategy is "stalled", and it does not change win rates.
    """

    stop_reasons: dict[str, Counter[str]] = defaultdict(Counter)
    capped_runs: list[dict[str, Any]] = []
    for document in documents:
        status = _status(document)
        outcome = _outcome(document)
        raw_reason = outcome.get("stop_reason")
        if isinstance(raw_reason, str) and raw_reason.strip():
            stop_reasons[status][raw_reason] += 1
        phase_starts: list[EventRecord] = []
        last_interaction: tuple[EventRecord, int | None] | None = None
        current_turn: int | None = None
        for record in document.records:
            if not isinstance(record, EventRecord):
                continue
            if record.timing == "phase.start":
                phase_starts.append(record)
                raw_turn = record.payload.get("turn")
                turn = _nonnegative_int(raw_turn)
                if turn is not None:
                    current_turn = turn
            if record.status == "completed" and record.timing in _INTERACTION_EVENT_TIMINGS:
                last_interaction = (record, current_turn)
        if status != "capped":
            continue
        last_seq = -1 if last_interaction is None else int(last_interaction[0].seq)
        phases_since_last = sum(1 for event in phase_starts if int(event.seq) > last_seq)
        trailing_decisions = tuple(
            decision for decision in document.decisions if int(decision.seq) > last_seq
        )
        phases_played = _nonnegative_int(outcome.get("phases_played"))
        if phases_played is None:
            phases_played = len(phase_starts)
        turns_started = _nonnegative_int(outcome.get("turns_started"))
        actions_taken = _nonnegative_int(outcome.get("actions_taken"))
        phase_budget = _nonnegative_int(document.scenario.get("max_phases"))
        action_budget = _nonnegative_int(document.scenario.get("max_actions"))
        effect_budget = _nonnegative_int(outcome.get("effect_budget"))
        if effect_budget is None:
            effect_budget = _nonnegative_int(document.scenario.get("max_effects"))
        effects_interpreted = _nonnegative_int(outcome.get("effects_interpreted"))
        alive = outcome.get("alive")
        last_payload: dict[str, Any] | None = None
        if last_interaction is not None:
            event, turn = last_interaction
            last_payload = {
                "locator": TraceLocator(
                    game_id=document.game_id,
                    seed=document.seed,
                    seq=int(event.seq),
                    event_id=int(event.id),
                ).to_dict(),
                "timing": event.timing,
                "turn": turn,
                "actor": None if event.actor is None else int(event.actor),
            }
        capped_runs.append(
            {
                "game_id": document.game_id,
                "seed": document.seed,
                "stop_reason": (
                    raw_reason if isinstance(raw_reason, str) and raw_reason.strip() else None
                ),
                "phases_played": phases_played,
                "phase_budget": phase_budget,
                "phase_budget_fraction": (phases_played / phase_budget if phase_budget else None),
                "turns_started": turns_started,
                "actions_taken": actions_taken,
                "action_budget": action_budget,
                "action_budget_fraction": (
                    actions_taken / action_budget
                    if actions_taken is not None and action_budget
                    else None
                ),
                "effect_budget": effect_budget,
                "effects_interpreted": effects_interpreted,
                "effect_budget_fraction": (
                    effects_interpreted / effect_budget
                    if effects_interpreted is not None and effect_budget
                    else None
                ),
                "alive_count": len(alive) if isinstance(alive, list) else None,
                "last_interaction": last_payload,
                "phases_since_last_interaction": phases_since_last,
                "decisions_after_last_interaction": len(trailing_decisions),
                "decision_contexts_after_last_interaction": dict(
                    sorted(Counter(decision.context for decision in trailing_decisions).items())
                ),
            }
        )
    return {
        "stop_reason_counts": {
            status: dict(sorted(counts.items())) for status, counts in sorted(stop_reasons.items())
        },
        "capped_runs": capped_runs,
        "definitions": {
            "interaction_event_timings": sorted(_INTERACTION_EVENT_TIMINGS),
            "phase_budget_fraction": "outcome phases_played / scenario max_phases when recorded",
            "action_budget_fraction": "outcome actions_taken / scenario max_actions when recorded",
            "effect_budget_fraction": (
                "outcome effects_interpreted / recorded max_effects when stopped by max_effects"
            ),
            "phases_since_last_interaction": (
                "count of completed phase.start events after the last completed interaction "
                "event in the explicit timings list at trace cutoff"
            ),
            "interpretation": (
                "descriptive cutoff-tail facts only; not a stalled-strategy verdict or "
                "a replacement for resolving capped endpoints"
            ),
        },
    }


def _anomalies(
    documents: Sequence[TraceDocument], diagnostics: Mapping[str, TraceDiagnostic]
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for document in documents:
        diagnostic = diagnostics[document.game_id]
        for anomaly in diagnostic.anomalies:
            items.append(
                {
                    "game_id": document.game_id,
                    "seed": document.seed,
                    "status": _status(document),
                    "scope": anomaly.scope,
                    "kind": anomaly.kind,
                    "locator": {
                        "game_id": document.game_id,
                        "seed": document.seed,
                        "seq": anomaly.seq,
                    },
                    "detail": anomaly.detail,
                }
            )
    return items


def _dataset_provenance(documents: Sequence[TraceDocument]) -> dict[str, Any]:
    """Group recorded budgets and declared content/seat profiles for reproducibility."""

    budget_groups: dict[tuple[int | None, int | None, int | None], list[str]] = defaultdict(list)
    policy_counts: Counter[str] = Counter()
    general_groups: dict[str, list[str]] = defaultdict(list)
    general_id_groups: dict[str, list[str]] = defaultdict(list)
    role_groups: dict[str, list[str]] = defaultdict(list)
    environment_groups: dict[str, list[str]] = defaultdict(list)
    provenance_counts: dict[str, Counter[str]] = {
        "engine_digests": Counter(),
        "standard_rules_digests": Counter(),
        "strategy_runtime_digests": Counter(),
        "target_deck_digests": Counter(),
        "target_manifest_digests": Counter(),
        "target_manifest_statuses": Counter(),
        "schema_versions": Counter(),
    }
    for document in documents:
        scenario = document.scenario
        declared = scenario.get("environment")
        lock = declared.get("lock") if isinstance(declared, dict) else None
        environment_groups[json.dumps(lock, ensure_ascii=False, sort_keys=True)].append(
            document.game_id
        )
        phases = _nonnegative_int(scenario.get("max_phases"))
        actions = _nonnegative_int(scenario.get("max_actions"))
        effects = _nonnegative_int(scenario.get("max_effects"))
        budget_groups[(phases, actions, effects)].append(document.game_id)
        raw_policy = scenario.get("policy")
        if isinstance(raw_policy, str) and raw_policy.strip():
            policy_counts[raw_policy] += 1
        else:
            policy_counts["unknown"] += 1
        general_groups[
            json.dumps(scenario.get("generals"), ensure_ascii=False, sort_keys=True)
        ].append(document.game_id)
        assigned = (
            draft_evidence(document)["general_ids"]
            if scenario.get("select_generals") is True
            else scenario.get("general_ids")
        )
        general_id_groups[json.dumps(assigned, ensure_ascii=False, sort_keys=True)].append(
            document.game_id
        )
        role_groups[json.dumps(scenario.get("roles"), ensure_ascii=False, sort_keys=True)].append(
            document.game_id
        )
        provenance = scenario.get("provenance")
        if isinstance(provenance, dict):
            for count_key, provenance_key in (
                ("engine_digests", "engine_digest"),
                ("standard_rules_digests", "standard_rules_digest"),
                ("strategy_runtime_digests", "strategy_runtime_digest"),
                ("target_deck_digests", "target_deck_digest"),
                ("target_manifest_digests", "target_manifest_digest"),
                ("target_manifest_statuses", "target_manifest_status"),
            ):
                value = provenance.get(provenance_key)
                provenance_counts[count_key][
                    value if isinstance(value, str) and value.strip() else "unrecorded"
                ] += 1
            schemas = provenance.get("schemas")
            provenance_counts["schema_versions"][
                json.dumps(schemas, ensure_ascii=False, sort_keys=True)
                if isinstance(schemas, dict)
                else "unrecorded"
            ] += 1
        else:
            for counts in provenance_counts.values():
                counts["unrecorded"] += 1

    def grouped_payload(
        groups: Mapping[str, Sequence[str]],
        key: str,
    ) -> list[dict[str, Any]]:
        return [
            {
                key: json.loads(raw),
                "document_count": len(ids),
                "game_ids": sorted(ids),
            }
            for raw, ids in sorted(groups.items())
        ]

    budgets = [
        {
            "max_phases": phases,
            "max_actions": actions,
            "max_effects": effects,
            "document_count": len(ids),
            "game_ids": sorted(ids),
        }
        for (phases, actions, effects), ids in sorted(
            budget_groups.items(),
            key=lambda item: (
                item[0][0] is None,
                item[0][0] if item[0][0] is not None else 0,
                item[0][1] is None,
                item[0][1] if item[0][1] is not None else 0,
                item[0][2] is None,
                item[0][2] if item[0][2] is not None else 0,
            ),
        )
    ]
    return {
        "budgets": budgets,
        "declared_policies": dict(sorted(policy_counts.items())),
        "general_assignments": grouped_payload(general_groups, "generals"),
        "general_id_assignments": grouped_payload(general_id_groups, "general_ids"),
        "role_assignments": grouped_payload(role_groups, "roles"),
        **(
            {"declared_environments": grouped_payload(environment_groups, "lock")}
            if environment_groups.keys() - {"null"}
            else {}
        ),
        "implementation_provenance": {
            key: dict(sorted(counts.items())) for key, counts in provenance_counts.items()
        },
    }


def analyze_traces(
    documents: Sequence[TraceDocument],
    *,
    expected_skills: Mapping[str, SkillMode] | None = None,
    extra_metrics: Sequence[TraceMetric] = (),
) -> dict[str, Any]:
    """Produce one composable trace-first report without re-simulating games."""

    docs = tuple(documents)
    if not docs:
        raise ValueError("trace report needs at least one trace document")
    game_ids = [document.game_id for document in docs]
    if len(set(game_ids)) != len(game_ids):
        raise ValueError("trace report requires unique game_id values")
    expected = {str(skill): mode for skill, mode in (expected_skills or {}).items()}
    diagnostics = {
        document.game_id: analyze_trace(document, expected_skills=expected or None)
        for document in docs
    }
    status_counts = Counter(_status(document) for document in docs)
    rules_versions = sorted({document.rules_version for document in docs})
    policies: dict[str, list[str]] = defaultdict(list)
    for document in docs:
        for _player, version in sorted(document.policies.items()):
            policies[version].append(document.game_id)
    extensions: dict[str, Any] = {}
    for metric in extra_metrics:
        if metric.name in extensions:
            raise ValueError(f"duplicate trace metric {metric.name!r}")
        per_run: dict[str, Any] = {}
        observations: list[MetricObservation] = []
        for document in docs:
            observation = metric.compute(document)
            if not isinstance(observation, MetricObservation):
                raise TypeError(f"trace metric {metric.name!r} must return MetricObservation")
            observations.append(observation)
            per_run[document.game_id] = observation.to_dict()
        available_units = sorted(
            {observation.unit for observation in observations if observation.available}
        )
        if len(available_units) > 1:
            raise ValueError(
                f"trace metric {metric.name!r} returned inconsistent units: {available_units}"
            )
        unit = available_units[0] if available_units else None
        available = [observation for observation in observations if observation.available]
        unavailable_reasons = Counter(
            observation.unavailable_reason
            for observation in observations
            if not observation.available and observation.unavailable_reason is not None
        )
        numeric_values = [
            float(observation.value)
            for observation in available
            if isinstance(observation.value, (int, float))
            and not isinstance(observation.value, bool)
            and math.isfinite(float(observation.value))
        ]
        numeric_summary: dict[str, float] | None = None
        if available and len(numeric_values) == len(available):
            numeric_summary = {
                "sum": sum(numeric_values),
                "mean": sum(numeric_values) / len(numeric_values),
                "min": min(numeric_values),
                "max": max(numeric_values),
            }
        extensions[metric.name] = {
            "description": metric.description,
            "unit": unit,
            "summary": {
                "runs": len(observations),
                "available_runs": len(available),
                "unavailable_runs": len(observations) - len(available),
                "unavailable_reasons": dict(sorted(unavailable_reasons.items())),
                "evidence_locators": sum(len(observation.evidence) for observation in observations),
                "numeric": numeric_summary,
            },
            "per_run": per_run,
        }
    scenarios = sorted(str(document.scenario.get("mode", "unknown")) for document in docs)
    scenario_counts = dict(sorted(Counter(scenarios).items()))
    unverified_scenarios = sorted(
        mode for mode in scenario_counts if mode != "development-not-admitted"
    )
    provenance = _dataset_provenance(docs)
    return {
        "schema": TRACE_REPORT_SCHEMA,
        # Trace headers and outcome labels are self-reported data, not proof of
        # ruleset freeze or coverage-gate admission. A read-only trace report
        # therefore never promotes itself to an admitted formal experiment.
        "mode": "development-not-admitted",
        "admitted": False,
        "dataset": {
            "document_count": len(docs),
            "game_ids": game_ids,
            "seeds": [document.seed for document in docs],
            "rules_versions": rules_versions,
            **provenance,
            "scenario_modes": scenarios,
            "scenario_mode_counts": scenario_counts,
            "unverified_scenario_modes": unverified_scenarios,
            "policy_versions": {version: sorted(ids) for version, ids in sorted(policies.items())},
            "status_counts": dict(sorted(status_counts.items())),
            "analyzed_runs": sum(
                count for status, count in status_counts.items() if status in _SUCCESS_STATUSES
            ),
            "failed_runs": sum(
                count
                for status, count in status_counts.items()
                if status in _FAILED_STATUSES or status == "unknown-record"
            ),
        },
        "drafts": [
            draft_evidence(doc) for doc in docs if doc.scenario.get("select_generals") is True
        ],
        "win_rates": _win_rate_metrics(docs),
        "survival": _survival_metrics(docs),
        "termination": _termination_metrics(docs),
        "skills": _aggregate_skill_metrics(docs, diagnostics, expected_skills=expected or None),
        "resources": _resource_metrics(docs),
        "targeting_and_responses": _targeting_and_response_metrics(docs),
        "decision_agency": _decision_agency_metrics(docs),
        "complexity": _complexity_metrics(docs),
        "anomalies": _anomalies(docs, diagnostics),
        "extensions": extensions,
        "evidence_layers": {
            "trace_facts": "counts copied from trace events, decisions, state patches and ledgers",
            "descriptive_statistics": "win rates, Wilson intervals, means and censored endpoints",
            "policy_estimates": "not inferred by this report; policies remain external estimates",
            "hypotheses": (
                "not emitted; design judgments require explicit analysis beyond this report"
            ),
            "admission": (
                "development-not-admitted; trace scenario headers and local status labels "
                "cannot grant formal ruleset admission or strength evidence"
            ),
        },
        "limitations": [
            "trace-first report does not re-simulate or infer counterfactual marginal returns",
            "capped runs have censored endpoints and are excluded from win-rate denominators",
            "failed runs are reported separately and never counted as wins or losses",
            "target share, alive rates and response rates are descriptive proxies, "
            "not design verdicts",
            "recorded events and skill invocations include selectively dispatched sparse "
            "windows and no-effect listeners; compare them only under the same installed "
            "content/instrumentation, while opened resolution frames are unconditional",
            "wall-clock time is not present in semantic traces",
            "formal admission cannot be inferred from trace headers or status labels; "
            "non-development declarations remain unverified and are reported as unadmitted",
        ],
    }


def render_trace_report_markdown(report: Mapping[str, Any]) -> str:
    """Render a compact human-readable report from the machine-readable result."""

    dataset = report["dataset"]
    lines = [
        "# 参考池轨迹核验报告"
        if report.get("mode") == "reference-archive"
        else "# Trace-first 开发分析报告",
        "",
        "> 仅基于已保存语义轨迹的只读分析；不重新模拟。开发数据不构成正式准入或强度结论。",
        "",
        "## 数据集与状态",
        "",
        f"- 轨迹数：{dataset['document_count']}",
        f"- 种子：{', '.join(str(seed) for seed in dataset['seeds'])}",
        "- 预算（max_phases/max_actions/max_effects×轨迹数）："
        + "；".join(
            f"{row['max_phases']}/{row['max_actions']}/{row['max_effects']}×{row['document_count']}"
            for row in dataset["budgets"]
        ),
        f"- 声明内置策略：{dataset['declared_policies']}",
        f"- 状态分布：{dataset['status_counts']}",
        f"- 轨迹声明模式：{dataset['scenario_mode_counts']}",
        f"- 规则/内容版本：{', '.join(dataset['rules_versions'])}",
        f"- 实现 provenance：{dataset['implementation_provenance']}",
        f"- 已分析（正常终局+capped）：{dataset['analyzed_runs']}；失败：{dataset['failed_runs']}",
        "",
        "## 预算与截断诊断",
        "",
        f"- 停止原因：{report['termination']['stop_reason_counts']}",
        f"- capped 对局数：{len(report['termination']['capped_runs'])}",
    ]
    unverified_modes = dataset["unverified_scenario_modes"]
    if report.get("mode") == "reference-archive":
        archive = report["archive"]
        recorded = archive["recorded_reference"]
        lines.extend(
            [
                f"- 归档规则版本 `{recorded['ruleset_version']}`。",
                f"- 选将基线 `{archive['plan']['draft']}`，"
                f"抽样种子 `{archive['plan']['draft_seed']}`。",
                f"- 逐局索引摘要 `{archive['index_sha256']}`。",
                "- 此报告核对索引、原始字节与决定记录。"
                "规则准入只适用于运行时工作区，离线读取不重新授予准入。",
            ]
        )
    elif unverified_modes:
        lines.append(
            f"- 未获准的模式声明：{', '.join(unverified_modes)}；"
            "轨迹头部不能代替规则冻结与覆盖门禁，仍按未准入数据分析。"
        )
    lines.append(
        "- 范围：资源、目标、响应与技能漏斗聚合正常终局和 capped 轨迹；"
        "失败轨迹单列排除，capped 终局指标仍按删失处理。"
    )
    drafts = report.get("drafts", [])
    if drafts:
        complete = [row for row in drafts if row["status"] == "observed"]
        first = sum(row["first_options"] for row in complete)
        lines.extend(
            [
                "",
                "## 私下选将",
                "",
                f"已核对 {len(complete)}/{len(drafts)} 局的选项、决定与分配。"
                f"其中 {first}/{len(complete) * 8} 席选择菜单首项。"
                "主公先选，其他角色私选结束后一起公开。首项频率用于检查位置偏好，"
                "无法单独解释策略动机。逐席决定号和分配位置见 JSON 的 `drafts`。",
                "",
            ]
        )
        for draft in drafts:
            if draft["status"] != "observed":
                lines.append(f"- 种子 {draft['seed']} 的选将未核实，{draft['reason']}")
    capped_runs = report["termination"]["capped_runs"]
    if not capped_runs:
        lines.append("- 本批轨迹没有 capped 对局。")
    else:
        lines.extend(
            [
                "",
                "| seed | 对局 | stop_reason | 阶段/预算 | 行动/预算 | Effect/预算 | 存活 | "
                "距最后交互阶段 | 最后交互 | 之后决策 |",
                "| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: |",
            ]
        )
        for row in capped_runs:
            phase_fraction = (
                "不可用"
                if row["phase_budget_fraction"] is None
                else f"{row['phase_budget_fraction']:.3f}"
            )
            action_fraction = (
                "不可用"
                if row["action_budget_fraction"] is None
                else f"{row['action_budget_fraction']:.3f}"
            )
            effect_fraction = (
                "不可用"
                if row["effect_budget_fraction"] is None
                else f"{row['effect_budget_fraction']:.3f}"
            )
            last = row["last_interaction"]
            last_text = (
                "无"
                if last is None
                else f"turn {last['turn']} `{last['timing']}` seq {last['locator']['seq']}"
            )
            lines.append(
                f"| {row['seed']} | `{row['game_id']}` | {row['stop_reason'] or '未知'} | "
                f"{row['phases_played']}/{row['phase_budget']} ({phase_fraction}) | "
                f"{row['actions_taken']}/{row['action_budget']} ({action_fraction}) | "
                f"{row['effects_interpreted']}/{row['effect_budget']} ({effect_fraction}) | "
                f"{row['alive_count']} | {row['phases_since_last_interaction']} | "
                f"{last_text} | {row['decisions_after_last_interaction']} |"
            )
    lines.extend(
        [
            f"- 口径：{report['termination']['definitions']['interpretation']}",
            "",
            "## 身份与座次胜率（仅正常终局；Wilson 95%）",
            "",
            f"- 边际胜率基线：{report['win_rates']['marginal_baseline']['definition']}；"
            f"基线值 {report['win_rates']['marginal_baseline']['win_rate']}。",
            "",
            "| 分层 | 键 | 胜场 | 决胜终局样本 | 胜率 | 边际胜率 | 95% 区间 | "
            "capped 排除 | 平局排除 |",
            "| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |",
        ]
    )
    for layer_name, layer_key in (
        ("身份", "by_role"),
        ("座次", "by_seat"),
        ("武将/实例", "by_general"),
    ):
        for key, row in report["win_rates"][layer_key].items():
            lo_hi = row["wilson_95"]
            interval = f"{lo_hi[0]:.3f}–{lo_hi[1]:.3f}" if lo_hi else "不可用"
            rate = "不可用" if row["win_rate"] is None else f"{row['win_rate']:.3f}"
            marginal = (
                "不可用" if row["marginal_win_rate"] is None else f"{row['marginal_win_rate']:+.3f}"
            )
            lines.append(
                f"| {layer_name} | {key} | {row['wins']} | {row['terminal_samples']} | "
                f"{rate} | {marginal} | {interval} | {row['censored_samples_excluded']} | "
                f"{row['draw_samples_excluded']} |"
            )
    lines.extend(["", "## 技能漏斗", ""])
    if not report["skills"]:
        lines.append("- 未发现技能记录。")
    for skill, data in report["skills"].items():
        funnel = data["funnel"]
        rates = data["funnel_rates"]

        lines.extend(
            [
                f"### `{skill}`",
                "",
                f"- 模式：{data['mode_observations']}；机会定义："
                f"{data['opportunity_definition'] or '无单一总计'}",
                f"- 机会：{funnel['opportunities']['value']}；提供决策："
                f"{funnel['offer_decisions']['value']}；转化决策："
                f"{funnel['conversion_offer_decisions']['value']}；转化用牌："
                f"{funnel['virtual_card_commits']['value']}",
                f"- committed/completed/failed/declined："
                f"{funnel['committed']['value']}/{funnel['completed']['value']}/"
                f"{funnel['failed']['value']}/{funnel['declined']['value']}",
                "- 派生比率（描述性，非因果）：触发提交 "
                f"{_format_funnel_rate(rates['trigger_decision_commit'])}；主动技被选 "
                f"{_format_funnel_rate(rates['active_offer_selection'])}；处理完成 "
                f"{_format_funnel_rate(rates['handler_completion'])}；处理失败 "
                f"{_format_funnel_rate(rates['handler_failure'])}",
                f"- 直接效果：{data['direct_effects']}；规则效果：{data['rule_effects']}",
                "- 证据定位："
                + (
                    "；".join(
                        f"{label} seed={data['evidence'][category][0]['seed']} "
                        f"seq={data['evidence'][category][0]['seq']} "
                        f"invocation={data['evidence'][category][0]['invocation_id']}"
                        for label, category in (
                            ("机会", "opportunities"),
                            ("提供", "offers"),
                            ("提交", "committed"),
                            ("失败", "failed"),
                            ("规则效果", "rule_effects"),
                        )
                        if data["evidence"][category]
                    )
                    or "无"
                ),
                f"- 缺失观测：{data['missing_observations'] or '无'}",
                "",
            ]
        )
    moves = report["resources"]["card_moves"]
    draws = report["resources"]["draws"]
    health = report["resources"]["health"]
    lines.extend(
        [
            "## 资源流与生存代理",
            "",
            f"- 牌移动总数：{moves['total_moves']}；洗牌回收移动：{moves['recycle_moves']}",
            f"- 牌移动来源（按事件行为者）：{moves['by_source_actor']}；按原因："
            f"{moves['by_reason']}",
            f"- 摸牌：{draws['total_cards']} 张 / {draws['total_events']} 次事件，各座次："
            f"{draws['by_player']}；按来源技能：{draws['by_source_skill']}",
            f"- 伤害制造（按来源角色）：{health['damage_dealt_by_player']}；承受（按目标角色）："
            f"{health['damage_taken_by_player']}；按来源技能："
            f"{health['damage_dealt_by_source_skill']}；无来源伤害："
            f"{health['unattributed_damage_total']}",
            f"- 治疗恢复（按受益目标）：{health['healed_by_target_player']}；治疗来源（按行为者）："
            f"{health['healed_by_source_player']}；按来源技能："
            f"{health['healed_by_source_skill']}",
            f"- 体力/上限净变化：{health['observed_health_delta_by_player']} / "
            f"{health['observed_max_health_delta_by_player']}",
            "",
            "## 目标选择、响应与嘲讽代理",
            "",
        ]
    )
    targeting = report["targeting_and_responses"]["target_selections"]
    responses = report["targeting_and_responses"]["responses"]
    responder_text = "；".join(
        f"{player} 接受 {row['accepted']}/{row['total_windows']}（接受率 {row['accepted_rate']}）"
        for player, row in responses["responders"].items()
    )
    lines.extend(
        [
            f"- 非自身目标选择总数：{targeting['total_other_targets']}",
            f"- 各角色被选为目标次数：{targeting['times_targeted_by_other']}",
            f"- 目标份额（描述性嘲讽代理）：{targeting['taunt_target_share']}",
            f"- 响应窗口 {responses['total_windows']}；接受 {responses['accepted']}；"
            f"放弃/未采用 {responses['declined_or_not_taken']}；接受率 "
            f"{responses['accepted_rate']}",
            f"- 响应分类：{responses['breakdown']}",
            f"- 各回应者响应统计：{responder_text or '无'}",
            "",
            "## 决策参与与拒绝定位",
            "",
        ]
    )
    agency = report["decision_agency"]
    option_space = agency["option_space"]
    lines.extend(
        [
            f"- 决策总数：{agency['total_decisions']}；接受：{agency['accepted']}；"
            f"拒绝：{agency['rejected']}；接受率：{agency['accept_rate']}",
            f"- 各玩家决策参与：{agency['by_player']}",
            f"- 拒绝原因：{agency['rejected_reasons'] or '无'}",
            f"- 可见选项规模（合法选择空间代理）：平均 {option_space['mean_visible_options']}，"
            f"最大 {option_space['max_visible_options']}；按上下文见 JSON",
        ]
    )
    for example in agency["rejected_examples"]:
        locator = example["locator"]
        lines.append(
            f"  - 拒绝样例：game={example['game_id']} seed={example['seed']} "
            f"player={example['player']} decision={locator['decision_id']} "
            f"context={example['context']} reason={example['reason']}"
        )
    lines.extend(
        [
            "",
            "## 复杂度与异常定位",
            "",
            f"- 概括：{report['complexity']['aggregate']}",
            "- 口径：`resolution_nodes` 为无条件记录的语义结算帧（按 `frame_kind` 细分），"
            "不受仅观察/空监听技能影响；`events`、`invocations` 和 `records` 为已落迹的"
            "调度/轨迹量，稀疏时机仅在存在监听器时派发，跨安装内容比较时须固定仪表口径。",
            f"- 墙钟时间：不可用（{report['complexity']['timing']['reason']}）",
            f"- 异常数量：{len(report['anomalies'])}",
        ]
    )
    for anomaly in report["anomalies"][:20]:
        lines.append(
            f"  - `{anomaly['kind']}` game={anomaly['game_id']} seed={anomaly['seed']} "
            f"seq={anomaly['locator'].get('seq')} detail={anomaly['detail']}"
        )
    if report["extensions"]:
        lines.extend(["", "## 外部追加指标", ""])
        for name, data in report["extensions"].items():
            lines.append(f"- `{name}`：{data['description']}")
            summary = data["summary"]
            numeric = summary["numeric"]
            if numeric is None:
                value_summary = "无可用数值汇总"
            else:
                value_summary = (
                    f"sum={numeric['sum']:.6g}, mean={numeric['mean']:.6g}, "
                    f"min={numeric['min']:.6g}, max={numeric['max']:.6g}"
                )
            lines.append(
                f"  - 可用 {summary['available_runs']}/{summary['runs']}；"
                f"单位 {data['unit'] or '不可用'}；{value_summary}；"
                f"证据定位符 {summary['evidence_locators']} 条"
            )
            if summary["unavailable_reasons"]:
                lines.append(f"  - 不可用原因：{summary['unavailable_reasons']}")
            for game_id, row in sorted(data["per_run"].items()):
                if not row["available"]:
                    lines.append(f"  - `{game_id}`：不可用（{row['unavailable_reason']}）")
                    continue
                evidence = row["evidence"]
                locator_text = ""
                if evidence:
                    first = evidence[0]
                    locator_text = (
                        f"；证据 {len(evidence)} 条，首条 seq={first['seq']} "
                        f"event={first['event_id']} decision={first['decision_id']}"
                    )
                lines.append(f"  - `{game_id}`：{row['value']} {row['unit']}{locator_text}")
    lines.extend(["", "## 限制", ""])
    lines.extend(f"- {item}" for item in report["limitations"])
    lines.append("")
    return "\n".join(lines)


__all__ = [
    "TRACE_REPORT_SCHEMA",
    "MetricObservation",
    "TraceLocator",
    "TraceMetric",
    "analyze_traces",
    "locate_decision",
    "locate_event",
    "locate_record",
    "render_trace_report_markdown",
    "trace_scalar_metrics",
    "trace_status",
]
