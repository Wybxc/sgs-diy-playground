"""Controlled development comparisons between versioned policy programs.

Each variant supplies a fresh policy factory over the same production content,
roles, seeds and budgets. Reports preserve actual policy/strategy versions,
legality counts, policy-side telemetry separately from rule facts, and
trace-first metrics. Capped and failed runs are never reported as losses.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sgs.contracts.choice import ChoiceView, Selection
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import TraceDocument
from sgs.rules.identity import Role
from sgs.rules.sdk import ContentBundle
from sgs.simulation.development_diagnostics import SkillMode, analyze_trace
from sgs.simulation.experiment_design import (
    ResearchQuestion,
    ScenarioBlock,
    analyze_paired_blocks,
    balanced_identity_blocks,
)
from sgs.simulation.production import (
    DEFAULT_MAX_EFFECTS,
    BuiltinPolicy,
    DevelopmentConfig,
    PolicyFactory,
    run_development_game,
)
from sgs.simulation.trace_comparison import paired_scalar_metric_differences
from sgs.simulation.trace_report import (
    TRACE_REPORT_SCHEMA,
    analyze_traces,
    locate_decision,
    trace_scalar_metrics,
)
from sgs.strategy.content import StrategyBundle
from sgs.trace.serde import document_to_json

from .provenance import implementation_provenance

POLICY_EXPERIMENT_SCHEMA = "sgs.policy-experiment/1"
_SUCCESS_STATUSES = frozenset({"capped", "development-terminal"})


def _rationale_group_sort_key(
    group: Mapping[str, Any],
) -> tuple[int, str, bool, tuple[str, ...], str]:
    return (
        -int(group["count"]),
        str(group["context"]),
        bool(group["covered"]),
        tuple(str(source) for source in group["sources"]),
        str(group["fallback"]),
    )


@dataclass(frozen=True, slots=True)
class PolicyVariant:
    """One policy program/factory evaluated under a shared experiment spec."""

    name: str
    policy_factory: PolicyFactory
    description: str = ""
    scenario_policy: BuiltinPolicy = "structured"
    strategy_manifest: Mapping[str, Any] | None = None
    strategy_bundle: StrategyBundle | None = None
    block_policy_factory: Callable[[ScenarioBlock], PolicyFactory] | None = None
    content: ContentBundle | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("policy variant needs a non-empty name")
        if not callable(self.policy_factory):
            raise ValueError("policy variant factory must be callable")
        if self.scenario_policy not in {"uniform", "structured"}:
            raise ValueError("scenario_policy must be uniform or structured")
        if self.strategy_bundle is not None and not isinstance(
            self.strategy_bundle, StrategyBundle
        ):
            raise TypeError("strategy_bundle must be a StrategyBundle or None")
        if self.block_policy_factory is not None and not callable(self.block_policy_factory):
            raise ValueError("block_policy_factory must be callable or None")
        if self.content is not None and not isinstance(self.content, ContentBundle):
            raise TypeError("variant content must be a ContentBundle or None")

    def policy_factory_for_block(self, block: ScenarioBlock) -> PolicyFactory:
        if self.block_policy_factory is not None:
            factory = self.block_policy_factory(block)
            if not callable(factory):
                raise TypeError("block_policy_factory must return a PolicyFactory")
            return factory
        return self.policy_factory

    def resolved_content(self, shared: ContentBundle) -> ContentBundle:
        return shared if self.content is None else self.content

    def resolved_strategy_manifest(self) -> dict[str, Any] | None:
        if self.strategy_bundle is None:
            return None if self.strategy_manifest is None else dict(self.strategy_manifest)
        manifest = self.strategy_bundle.manifest()
        if self.strategy_manifest is not None:
            manifest.update(self.strategy_manifest)
        return manifest


@dataclass(frozen=True, slots=True)
class PolicyExperimentSpec:
    """Fixed-layout or blocked comparisons with predeclared conditions."""

    experiment_id: str
    seeds: tuple[int, ...] = ()
    generals: tuple[str, ...] = ()
    roles: Mapping[PlayerId, Role] | None = None
    max_phases: int = 96
    max_actions: int = 300
    max_effects: int = DEFAULT_MAX_EFFECTS
    expected_skills: Mapping[SkillId | str, SkillMode] = field(default_factory=dict)
    blocks: tuple[ScenarioBlock, ...] = ()
    research_question: ResearchQuestion | None = None
    bootstrap_seed: int = 0
    bootstrap_resamples: int = 2000

    def __post_init__(self) -> None:
        if not isinstance(self.experiment_id, str) or not self.experiment_id.strip():
            raise ValueError("policy experiment needs a non-empty experiment_id")
        if not isinstance(self.bootstrap_seed, int) or isinstance(self.bootstrap_seed, bool):
            raise ValueError("bootstrap_seed must be an integer")
        if (
            isinstance(self.bootstrap_resamples, bool)
            or not isinstance(self.bootstrap_resamples, int)
            or self.bootstrap_resamples <= 0
        ):
            raise ValueError("bootstrap_resamples must be a positive integer")
        if self.blocks:
            if self.seeds or self.generals or self.roles is not None:
                raise ValueError(
                    "blocked spec must define blocks instead of fixed seeds, generals, or roles"
                )
            if any(not isinstance(block, ScenarioBlock) for block in self.blocks):
                raise TypeError("blocks must contain ScenarioBlock values")
            if len({block.block_id for block in self.blocks}) != len(self.blocks):
                raise ValueError("scenario block ids must be unique")
            if len({block.seed for block in self.blocks}) != len(self.blocks):
                raise ValueError("scenario block seeds must be unique")
            if self.research_question is None:
                raise ValueError("blocked policy experiment needs a predeclared research_question")
        else:
            if not self.seeds or any(
                isinstance(seed, bool) or not isinstance(seed, int) for seed in self.seeds
            ):
                raise ValueError("policy experiment needs integer seeds")
            if len(self.seeds) != len(set(self.seeds)):
                raise ValueError("policy experiment seeds must be unique")
            if len(self.generals) != 8 or any(
                not isinstance(name, str) or not name.strip() for name in self.generals
            ):
                raise ValueError("policy experiment expects eight named general seats")
        if self.max_phases <= 0 or self.max_actions <= 0 or self.max_effects <= 0:
            raise ValueError("policy experiment budgets must be positive")


def _skill_summary(document: Any, expected_skills: Mapping[str, SkillMode]) -> dict[str, Any]:
    diagnostic = analyze_trace(document, expected_skills=expected_skills or None)
    if diagnostic.metrics_status != "observed":
        return {"status": diagnostic.metrics_status}
    summary: dict[str, Any] = {}
    for skill in diagnostic.skills:
        summary[skill.skill] = {
            "opportunities": skill.opportunities,
            "offer_decisions": skill.offer_decisions,
            "conversion_offer_decisions": skill.conversion_offer_decisions,
            "conversion_actions_offered": skill.conversion_actions_offered,
            "virtual_card_commits": skill.virtual_card_commits,
            "committed": skill.committed,
            "completed": skill.completed,
            "failed": skill.failed,
            "rule_effects_applied": skill.rule_effects_applied,
            "rule_effects_revoked": skill.rule_effects_revoked,
            "rule_effects_active_at_end": skill.rule_effects_active_at_end,
        }
    return {"status": "observed", "skills": summary}


def _trace_selected_label(choice: ChoiceView, selection: Selection | None) -> str | None:
    if selection is None:
        return None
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


def summarize_policy_telemetry(
    policies: Mapping[PlayerId, Any],
    document: TraceDocument | None = None,
) -> dict[str, Any]:
    """Summarize policy-side decisions and link them to one complete rule trace."""

    observations: list[tuple[PlayerId, Any]] = []
    retries: list[dict[str, Any]] = []
    resource_scores: list[dict[str, Any]] = []
    for player, policy in policies.items():
        telemetry = getattr(policy, "telemetry", None)
        if telemetry is not None and hasattr(telemetry, "total_decisions"):
            observations.append((player, telemetry))
    if not observations:
        return {
            "policy_instances": len(policies),
            "instances_with_telemetry": 0,
            "total_decisions": None,
            "covered_decisions": None,
            "uncovered_rate": None,
            "fallback_counts": {},
            "unknown_selected_decisions": None,
            "unknown_selected_rate": None,
            "unknown_action_kind_counts": {},
            "source_counts": {},
            "rationale_groups": [],
            "trace_decision_links": {
                "trace_decisions": 0 if document is None else len(document.decisions),
                "telemetry_decisions": 0,
                "linked_decisions": 0,
                "missing_trace_records": 0,
                "trace_decisions_without_rationale": 0,
                "selection_mismatches": 0,
            },
            "decision_rationale_samples": [],
            "skipped_retries": [],
            "resource_scores": [],
        }
    total = sum(item.total_decisions for _player, item in observations)
    covered = sum(item.covered_decisions for _player, item in observations)
    unknown_selected = sum(item.unknown_selected_decisions for _player, item in observations)
    fallbacks: Counter[str] = Counter()
    sources: Counter[str] = Counter()
    unknown_kinds: Counter[str] = Counter()
    for _player, item in observations:
        fallbacks.update(item.fallback_counts)
        unknown_kinds.update(item.unknown_action_kind_counts)
        for decision in item.decisions:
            sources.update(decision.sources)
    trace_records = () if document is None else document.decisions
    trace_by_id = {int(record.decision_id): record for record in trace_records}
    linked_ids: set[int] = set()
    missing_trace_records = 0
    selection_mismatches = 0
    representative_entries: dict[
        tuple[str, bool, tuple[str, ...], str | None],
        dict[str, Any],
    ] = {}
    grouped: dict[
        tuple[str, bool, tuple[str, ...], str | None],
        tuple[int, Counter[str], list[int]],
    ] = {}
    for player, item in observations:
        for rationale in item.decisions:
            for score in getattr(rationale, "resource_scores", ()):
                resource_scores.append(
                    {
                        "player": int(player),
                        "decision_id": int(rationale.decision_id),
                        "selected": score.handle == rationale.selected_handle,
                        **score.to_dict(),
                    }
                )
            for handle, earlier in getattr(rationale, "skipped_retries", ()):
                retries.append(
                    {
                        "player": int(player),
                        "decision_id": int(rationale.decision_id),
                        "handle": handle,
                        "attempted_at": int(earlier),
                    }
                )
            record = trace_by_id.get(int(rationale.decision_id))
            trace_entry: dict[str, Any] | None = None
            if record is not None and document is not None and int(record.player) == int(player):
                linked_ids.add(int(rationale.decision_id))
                trace_label = _trace_selected_label(record.view, record.selected)
                matches = rationale.selected_label == trace_label
                if not matches:
                    selection_mismatches += 1
                trace_entry = {
                    "locator": locate_decision(document, record).to_dict(),
                    "accepted": record.accepted,
                    "context": record.context,
                    "source_skill": (
                        None if record.source_skill is None else str(record.source_skill)
                    ),
                    "selected_label": trace_label,
                    "matches_policy_selection": matches,
                }
            else:
                missing_trace_records += 1
            key = (
                rationale.context,
                bool(rationale.covered),
                tuple(rationale.sources),
                rationale.fallback,
            )
            if key not in representative_entries:
                representative_entries[key] = {
                    "player": int(player),
                    "decision_id": int(rationale.decision_id),
                    "context": rationale.context,
                    "choice_kind": rationale.choice_kind,
                    "selected_kind": rationale.selected_kind,
                    "selected_handle": rationale.selected_handle,
                    "policy_selected_label": rationale.selected_label,
                    "covered": rationale.covered,
                    "sources": list(rationale.sources),
                    "fallback": rationale.fallback,
                    "score_snapshot": (
                        None
                        if rationale.score_snapshot is None
                        else rationale.score_snapshot.to_dict()
                    ),
                    "cognition_evidence": [item.to_dict() for item in rationale.cognition_evidence],
                    "response_gate": (
                        None
                        if rationale.response_gate is None
                        else rationale.response_gate.to_dict()
                    ),
                    "trace": trace_entry,
                }
            if key not in grouped:
                grouped[key] = (0, Counter(), [])
            count, label_counts, score_margins = grouped[key]
            if rationale.selected_label is not None:
                label_counts[rationale.selected_label] += 1
            if (
                rationale.score_snapshot is not None
                and rationale.score_snapshot.score_margin is not None
            ):
                score_margins.append(rationale.score_snapshot.score_margin)
            grouped[key] = (count + 1, label_counts, score_margins)
    rationale_samples = sorted(
        representative_entries.values(),
        key=lambda entry: (entry["decision_id"], entry["player"]),
    )
    linkable_players = {int(player) for player, _item in observations}
    trace_decisions_without_rationale = sum(
        1
        for record in trace_records
        if int(record.player) in linkable_players and int(record.decision_id) not in linked_ids
    )
    rationale_groups: list[dict[str, Any]] = [
        {
            "context": key[0],
            "covered": key[1],
            "sources": list(key[2]),
            "fallback": key[3],
            "count": count,
            "scored_decisions": len(score_margins),
            "score_margin_sum": sum(score_margins),
            "mean_score_margin": (
                sum(score_margins) / len(score_margins) if score_margins else None
            ),
            "selected_labels": [
                {"label": label, "count": label_count}
                for label, label_count in sorted(
                    label_counts.items(), key=lambda item: (-item[1], item[0])
                )
            ],
        }
        for key, (count, label_counts, score_margins) in grouped.items()
    ]
    rationale_groups.sort(key=_rationale_group_sort_key)
    return {
        "policy_instances": len(policies),
        "instances_with_telemetry": len(observations),
        "total_decisions": total,
        "covered_decisions": covered,
        "uncovered_rate": (total - covered) / total if total else None,
        "fallback_counts": dict(sorted(fallbacks.items())),
        "unknown_selected_decisions": unknown_selected,
        "unknown_selected_rate": unknown_selected / total if total else None,
        "unknown_action_kind_counts": dict(sorted(unknown_kinds.items())),
        "source_counts": dict(sorted(sources.items())),
        "rationale_groups": rationale_groups,
        "trace_decision_links": {
            "trace_decisions": len(trace_records),
            "telemetry_decisions": total,
            "linked_decisions": len(linked_ids),
            "missing_trace_records": missing_trace_records,
            "trace_decisions_without_rationale": trace_decisions_without_rationale,
            "selection_mismatches": selection_mismatches,
        },
        "decision_rationale_samples": rationale_samples,
        "skipped_retries": sorted(retries, key=lambda row: row["decision_id"]),
        "resource_scores": sorted(resource_scores, key=lambda row: row["decision_id"]),
    }


def _aggregate_entries(entries: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    statuses = Counter(str(entry["status"]) for entry in entries)
    analyzed = [entry for entry in entries if entry["status"] in _SUCCESS_STATUSES]
    stop_reasons = Counter(
        str(entry["outcome"].get("stop_reason"))
        for entry in analyzed
        if entry["status"] == "capped" and isinstance(entry.get("outcome"), dict)
    )
    telemetry_totals: Counter[str] = Counter()
    telemetry_sources: Counter[str] = Counter()
    telemetry_fallbacks: Counter[str] = Counter()
    telemetry_unknown_kinds: Counter[str] = Counter()
    telemetry_links: Counter[str] = Counter()
    telemetry_groups: dict[
        tuple[str, bool, tuple[str, ...], str | None],
        tuple[int, Counter[str], int, int],
    ] = {}
    telemetry_instances = 0
    for entry in entries:
        telemetry = entry["policy_telemetry"]
        if telemetry["instances_with_telemetry"]:
            telemetry_instances += telemetry["instances_with_telemetry"]
            if telemetry["total_decisions"] is not None:
                telemetry_totals["total_decisions"] += telemetry["total_decisions"]
                telemetry_totals["covered_decisions"] += telemetry["covered_decisions"]
            if telemetry.get("unknown_selected_decisions") is not None:
                telemetry_totals["unknown_selected_decisions"] += telemetry[
                    "unknown_selected_decisions"
                ]
            telemetry_sources.update(telemetry["source_counts"])
            telemetry_fallbacks.update(telemetry["fallback_counts"])
            telemetry_unknown_kinds.update(telemetry.get("unknown_action_kind_counts", {}))
            telemetry_links.update(telemetry.get("trace_decision_links", {}))
            for group in telemetry.get("rationale_groups", []):
                key = (
                    str(group["context"]),
                    bool(group["covered"]),
                    tuple(group["sources"]),
                    group["fallback"],
                )
                previous_count, labels, scored, margin_sum = telemetry_groups.get(
                    key,
                    (0, Counter(), 0, 0),
                )
                labels.update(
                    {
                        str(item["label"]): int(item["count"])
                        for item in group.get("selected_labels", [])
                    }
                )
                telemetry_groups[key] = (
                    previous_count + int(group["count"]),
                    labels,
                    scored + int(group.get("scored_decisions", 0)),
                    margin_sum + int(group.get("score_margin_sum", 0)),
                )
    total_decisions = telemetry_totals.get("total_decisions", 0)
    covered_decisions = telemetry_totals.get("covered_decisions", 0)
    unknown_selected_decisions = telemetry_totals.get("unknown_selected_decisions", 0)
    progress = {
        key: (
            sum(
                int(entry["outcome"].get(key, 0))
                for entry in analyzed
                if isinstance(entry.get("outcome"), dict)
            )
            / len(analyzed)
            if analyzed
            else None
        )
        for key in ("phases_played", "turns_started", "actions_taken")
    }
    accepted = sum(int(entry["legality"]["accepted_decisions"]) for entry in entries)
    rejected = sum(int(entry["legality"]["rejected_decisions"]) for entry in entries)
    rationale_groups: list[dict[str, Any]] = [
        {
            "context": key[0],
            "covered": key[1],
            "sources": list(key[2]),
            "fallback": key[3],
            "count": count,
            "scored_decisions": scored,
            "score_margin_sum": margin_sum,
            "mean_score_margin": margin_sum / scored if scored else None,
            "selected_labels": [
                {"label": label, "count": label_count}
                for label, label_count in sorted(
                    labels.items(), key=lambda item: (-item[1], item[0])
                )
            ],
        }
        for key, (count, labels, scored, margin_sum) in telemetry_groups.items()
    ]
    rationale_groups.sort(key=_rationale_group_sort_key)
    return {
        "status_counts": dict(sorted(statuses.items())),
        "runs": len(entries),
        "analyzed_runs": len(analyzed),
        "failed_runs": len(entries) - len(analyzed),
        "capped_runs": statuses["capped"],
        "terminal_runs": statuses["development-terminal"],
        "capped_stop_reasons": dict(sorted(stop_reasons.items())),
        "progress": progress,
        "legality": {
            "accepted_decisions": accepted,
            "rejected_decisions": rejected,
            "rejection_rate": rejected / (accepted + rejected) if accepted + rejected else None,
        },
        "policy_telemetry": {
            "instances_with_telemetry": telemetry_instances,
            "total_decisions": total_decisions if telemetry_instances else None,
            "covered_decisions": covered_decisions if telemetry_instances else None,
            "uncovered_rate": (
                (total_decisions - covered_decisions) / total_decisions
                if telemetry_instances and total_decisions
                else None
            ),
            "fallback_counts": dict(sorted(telemetry_fallbacks.items())),
            "unknown_selected_decisions": (
                unknown_selected_decisions if telemetry_instances else None
            ),
            "unknown_selected_rate": (
                unknown_selected_decisions / total_decisions
                if telemetry_instances and total_decisions
                else None
            ),
            "unknown_action_kind_counts": dict(sorted(telemetry_unknown_kinds.items())),
            "source_counts": dict(sorted(telemetry_sources.items())),
            "rationale_groups": rationale_groups,
            "trace_decision_links": dict(sorted(telemetry_links.items())),
        },
    }


def _paired_comparison(
    baseline: str,
    treatment: str,
    base_entries: Sequence[Mapping[str, Any]],
    treat_entries: Sequence[Mapping[str, Any]],
    skills: Sequence[str],
) -> dict[str, Any]:
    base = {int(entry["seed"]): entry for entry in base_entries}
    treat = {int(entry["seed"]): entry for entry in treat_entries}
    paired = sorted(set(base) & set(treat))
    successful = [
        seed
        for seed in paired
        if base[seed]["status"] in _SUCCESS_STATUSES and treat[seed]["status"] in _SUCCESS_STATUSES
    ]
    terminal = [
        seed
        for seed in successful
        if base[seed]["status"] == "development-terminal"
        and treat[seed]["status"] == "development-terminal"
    ]

    def outcome_diff(key: str) -> dict[str, Any]:
        differences = {
            str(seed): int(treat[seed]["outcome"].get(key, 0))
            - int(base[seed]["outcome"].get(key, 0))
            for seed in successful
        }
        return {
            "paired_differences": differences,
            "sum": sum(differences.values()),
            "positive_seeds": sum(value > 0 for value in differences.values()),
            "zero_seeds": sum(value == 0 for value in differences.values()),
            "negative_seeds": sum(value < 0 for value in differences.values()),
        }

    skill_differences: dict[str, Any] = {}
    metrics = (
        "offer_decisions",
        "conversion_offer_decisions",
        "conversion_actions_offered",
        "virtual_card_commits",
        "committed",
        "completed",
        "failed",
        "rule_effects_applied",
        "rule_effects_revoked",
    )
    for skill in skills:
        skill_differences[skill] = {}
        for metric in metrics:
            differences = {}
            observed = True
            for seed in successful:
                base_summary = base[seed]["skill_summary"]
                treat_summary = treat[seed]["skill_summary"]
                base_value = (
                    base_summary.get("skills", {}).get(skill, {}).get(metric)
                    if base_summary.get("status") == "observed"
                    else None
                )
                treat_value = (
                    treat_summary.get("skills", {}).get(skill, {}).get(metric)
                    if treat_summary.get("status") == "observed"
                    else None
                )
                if not isinstance(base_value, int) or not isinstance(treat_value, int):
                    observed = False
                    break
                differences[str(seed)] = treat_value - base_value
            skill_differences[skill][metric] = {
                "paired_differences": differences if observed else {},
                "total_difference": sum(differences.values()) if observed else None,
                "metric_observed_for_all_pairs": observed and bool(successful),
            }
    winner_agreement = 0
    for seed in terminal:
        base_victory = base[seed]["outcome"].get("victory")
        treat_victory = treat[seed]["outcome"].get("victory")
        if isinstance(base_victory, dict) and base_victory == treat_victory:
            winner_agreement += 1
    base_scalars = {seed: entry["trace_scalars"] for seed, entry in base.items()}
    treat_scalars = {seed: entry["trace_scalars"] for seed, entry in treat.items()}
    return {
        "baseline": baseline,
        "treatment": treatment,
        "paired_seeds": paired,
        "paired_successful_seeds": successful,
        "paired_terminal_seeds": terminal,
        "status_changes": {
            str(seed): {
                "baseline": base[seed]["status"],
                "treatment": treat[seed]["status"],
            }
            for seed in paired
            if base[seed]["status"] != treat[seed]["status"]
        },
        "progress_metric_differences": {
            key: outcome_diff(key) for key in ("phases_played", "turns_started", "actions_taken")
        },
        "skill_metric_differences": skill_differences,
        "trace_metric_differences": paired_scalar_metric_differences(
            base_scalars,
            treat_scalars,
            successful,
        ),
        "terminal_winner_agreement": {
            "paired_terminal_runs": len(terminal),
            "same_winner_runs": winner_agreement,
        },
        "interpretation": (
            "paired seed/id-budget comparison under one fixed content and role layout; "
            "capped/failed seeds are not wins or losses and differences are not formal "
            "strength claims"
        ),
    }


def _capturing_factory(factory: PolicyFactory, created: dict[PlayerId, Any]) -> PolicyFactory:
    def capturing(game_id: str, player: PlayerId, seed: int) -> Any:
        policy = factory(game_id, player, seed)
        created[player] = policy
        return policy

    return capturing


def run_policy_experiment(
    spec: PolicyExperimentSpec,
    variants: Sequence[PolicyVariant],
    *,
    content: ContentBundle,
    trace_dir: Path | None = None,
    baseline: str | None = None,
    comparison_pairs: Sequence[tuple[str, str]] = (),
    replay_seed: int | None = None,
) -> dict[str, Any]:
    """Run all policy variants over identical seeds and return a JSON-ready report."""

    if not variants:
        raise ValueError("policy experiment needs at least one variant")
    names = [variant.name for variant in variants]
    if len(names) != len(set(names)):
        raise ValueError("policy variant names must be unique")
    if baseline is not None and baseline not in names:
        raise ValueError(f"unknown baseline variant {baseline!r}")
    normalized_pairs: list[tuple[str, str]] = []
    seen_pairs: set[tuple[str, str]] = set()
    for raw_pair in comparison_pairs:
        if (
            not isinstance(raw_pair, tuple)
            or len(raw_pair) != 2
            or any(not isinstance(name, str) or not name for name in raw_pair)
        ):
            raise ValueError("comparison_pairs must contain (baseline, treatment) string pairs")
        pair_baseline, treatment = raw_pair
        if pair_baseline not in names:
            raise ValueError(f"unknown comparison baseline variant {pair_baseline!r}")
        if treatment not in names:
            raise ValueError(f"unknown comparison treatment variant {treatment!r}")
        if pair_baseline == treatment:
            raise ValueError("comparison pair needs two different variants")
        if raw_pair in seen_pairs:
            raise ValueError(f"duplicate comparison pair {raw_pair!r}")
        seen_pairs.add(raw_pair)
        normalized_pairs.append(raw_pair)
    experiment_seeds = tuple(block.seed for block in spec.blocks) if spec.blocks else spec.seeds
    if replay_seed is not None and replay_seed not in experiment_seeds:
        raise ValueError("replay_seed must be one of the experiment seeds")
    if spec.blocks:
        units: list[
            tuple[
                ScenarioBlock | None,
                int,
                Mapping[PlayerId, Role] | None,
                tuple[str, ...] | None,
                str,
            ]
        ] = [
            (block, block.seed, block.roles, block.generals, block.block_id)
            for block in spec.blocks
        ]
    else:
        units = [(None, seed, spec.roles, spec.generals, str(seed)) for seed in spec.seeds]
    expected = {str(skill): mode for skill, mode in spec.expected_skills.items()}
    variant_reports: dict[str, Any] = {}
    entries_by_variant: dict[str, list[dict[str, Any]]] = {}
    traces_by_variant: dict[str, dict[int, Any]] = {}
    for variant in variants:
        entries: list[dict[str, Any]] = []
        traces: dict[int, Any] = {}
        all_versions: set[str] = set()
        variant_rationale_samples: dict[
            tuple[str, bool, tuple[str, ...], str | None],
            dict[str, Any],
        ] = {}
        variant_content = variant.resolved_content(content)
        for block, seed, roles, generals, unit_key in units:
            config = DevelopmentConfig(
                seed=seed,
                game_id=f"{spec.experiment_id}-{variant.name}-{unit_key}",
                max_phases=spec.max_phases,
                max_actions=spec.max_actions,
                max_effects=spec.max_effects,
                roles=roles,
                policy=variant.scenario_policy,
                generals=generals,
            )
            created: dict[PlayerId, Any] = {}
            factory = (
                variant.policy_factory_for_block(block)
                if block is not None
                else variant.policy_factory
            )

            run = run_development_game(
                config,
                _capturing_factory(factory, created),
                content=variant_content,
            )
            all_versions.update(run.trace.policies.values())
            traces[seed] = run.trace
            trace_path: str | None = None
            if trace_dir is not None:
                path = trace_dir / variant.name / f"{unit_key}.trace.json"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(document_to_json(run.trace, indent=2), encoding="utf-8")
                trace_path = str(path)
            decision_records = run.trace.decisions
            accepted = sum(1 for record in decision_records if record.accepted)
            rejected = len(decision_records) - accepted
            telemetry_summary = summarize_policy_telemetry(created, run.trace)
            for sample in telemetry_summary.pop("decision_rationale_samples", []):
                key = (
                    str(sample["context"]),
                    bool(sample["covered"]),
                    tuple(sample["sources"]),
                    sample["fallback"],
                )
                variant_rationale_samples.setdefault(key, sample)
            entries.append(
                {
                    "block_id": None if block is None else block.block_id,
                    "seed": seed,
                    "game_id": run.trace.game_id,
                    "status": run.status,
                    "error": run.error,
                    "rules_version": run.trace.rules_version,
                    "policy_versions": dict(run.trace.policies),
                    "general_ids": run.trace.scenario.get("general_ids"),
                    "policy_telemetry": telemetry_summary,
                    "legality": {
                        "accepted_decisions": accepted,
                        "rejected_decisions": rejected,
                    },
                    "skill_summary": _skill_summary(run.trace, expected),
                    "trace_scalars": trace_scalar_metrics(run.trace),
                    "outcome": run.trace.outcome,
                    "trace_path": trace_path,
                }
            )
        entries_by_variant[variant.name] = entries
        traces_by_variant[variant.name] = traces
        trace_analysis = analyze_traces(
            tuple(traces[seed] for _block, seed, _roles, _generals, _key in units),
            expected_skills=expected or None,
        )
        rationale_samples = sorted(
            variant_rationale_samples.values(),
            key=lambda sample: (int(sample["decision_id"]), int(sample["player"])),
        )
        variant_reports[variant.name] = {
            "description": variant.description,
            "policy_versions_observed": sorted(all_versions),
            "strategy_manifest": variant.resolved_strategy_manifest(),
            "content": {
                "version": variant_content.version,
                "packages": [
                    {"name": pin.name, "version": pin.version, "digest": pin.digest}
                    for pin in variant_content.packages
                ],
            },
            "aggregate": _aggregate_entries(entries),
            "runs": entries,
            "trace_analysis": trace_analysis,
            "rationale_samples": rationale_samples,
            "rationale_samples_omitted": (
                None
                if all_versions == set()
                else sum(
                    int(entry["policy_telemetry"]["total_decisions"] or 0) for entry in entries
                )
                - len(rationale_samples)
            ),
        }

    def with_block_analysis(
        comparison: dict[str, Any],
        pair_baseline: str,
        treatment: str,
    ) -> dict[str, Any]:
        if spec.blocks:
            analysis_seed = int.from_bytes(
                hashlib.sha256(
                    f"{spec.bootstrap_seed}:{pair_baseline}:{treatment}".encode()
                ).digest()[:8],
                "big",
            )
            comparison["block_primary_analysis"] = analyze_paired_blocks(
                spec.blocks,
                entries_by_variant[pair_baseline],
                entries_by_variant[treatment],
                baseline=pair_baseline,
                treatment=treatment,
                bootstrap_seed=analysis_seed,
                bootstrap_resamples=spec.bootstrap_resamples,
            )
        return comparison

    comparisons: dict[str, Any] = {}
    if baseline is not None:
        for variant in variants:
            if variant.name == baseline:
                continue
            comparisons[variant.name] = with_block_analysis(
                _paired_comparison(
                    baseline,
                    variant.name,
                    entries_by_variant[baseline],
                    entries_by_variant[variant.name],
                    tuple(sorted(expected)),
                ),
                baseline,
                variant.name,
            )
    paired_comparisons = [
        with_block_analysis(
            _paired_comparison(
                pair_baseline,
                treatment,
                entries_by_variant[pair_baseline],
                entries_by_variant[treatment],
                tuple(sorted(expected)),
            ),
            pair_baseline,
            treatment,
        )
        for pair_baseline, treatment in normalized_pairs
    ]
    replay: dict[str, Any] | None = None
    if replay_seed is not None:
        replay_variants: dict[str, Any] = {}
        replay_unit = next(unit for unit in units if unit[1] == replay_seed)
        replay_block, _seed, replay_roles, replay_generals, replay_key = replay_unit
        for variant in variants:
            original = traces_by_variant[variant.name][replay_seed]
            original_status = (
                original.outcome.get("status") if isinstance(original.outcome, dict) else None
            )
            if original_status not in _SUCCESS_STATUSES:
                replay_variants[variant.name] = {
                    "consistent": None,
                    "skipped": True,
                    "reason": "failed runs do not have a replayable decision stream",
                    "status": original_status,
                }
                continue
            config = DevelopmentConfig(
                seed=replay_seed,
                game_id=f"{spec.experiment_id}-{variant.name}-{replay_key}",
                max_phases=spec.max_phases,
                max_actions=spec.max_actions,
                max_effects=spec.max_effects,
                roles=replay_roles,
                policy=variant.scenario_policy,
                generals=replay_generals,
            )
            replay_factory = (
                variant.policy_factory_for_block(replay_block)
                if replay_block is not None
                else variant.policy_factory
            )
            replayed = run_development_game(
                config,
                replay_factory,
                content=variant.resolved_content(content),
                replay=original,
            )
            if replayed.trace != original:
                raise RuntimeError(
                    f"policy replay diverged for variant {variant.name!r} seed {replay_seed}"
                )
            replay_variants[variant.name] = {
                "consistent": True,
                "skipped": False,
                "records": len(original.records),
                "status": original_status,
            }
        replay = {"seed": replay_seed, "variants": replay_variants}
        if replay_block is not None:
            replay["block_id"] = replay_block.block_id
    status_totals = Counter(
        entry["status"] for entries in entries_by_variant.values() for entry in entries
    )
    limitations = [
        "development-only policy comparison; not admitted for formal strength conclusions",
        "capped runs have censored endpoints and failed runs are excluded from win rates",
        "policy fallback/coverage counts are policy telemetry, not rule correctness evidence",
    ]
    if spec.blocks:
        limitations.extend(
            [
                "scenario blocks are deterministic legal allocations rather than a random sample "
                "of all possible roles, seats, rosters and opponents",
                "paired arms share block id, seed, roles, roster and budget, but the runtime has "
                "no common-random-number coupling; a changed decision may alter subsequent draws",
                "pooled seat/general win rates in trace analysis are descriptive; the primary "
                "inference uses one focus-seat outcome per independent scenario block",
            ]
        )
    else:
        limitations.append(
            "one fixed role/seat layout and bounded seeds cannot establish general game-theoretic "
            "value"
        )
    randomness = {
        "mechanism": "independent SeededChanceOracle per game seeded from its block seed",
        "common_random_numbers": False,
        "paired_arms_share_seed_roles_roster_and_budget": True,
    }
    design: dict[str, Any] = {
        "kind": "paired_scenario_blocks" if spec.blocks else "fixed_layout",
        "analysis_unit": (
            "independent scenario block with one predeclared focus-seat outcome"
            if spec.blocks
            else "fixed-layout game seed"
        ),
        "pairing_key": "block_id+seed" if spec.blocks else "seed",
        "randomness": randomness,
    }
    if spec.research_question is not None:
        design["research_question"] = spec.research_question.to_dict()
    return {
        "schema": POLICY_EXPERIMENT_SCHEMA,
        "trace_report_schema": TRACE_REPORT_SCHEMA,
        "provenance": implementation_provenance(),
        "experiment_id": spec.experiment_id,
        "mode": "development-not-admitted",
        "admitted": False,
        "config": {
            "seeds": list(experiment_seeds),
            "generals": list(spec.generals),
            "blocks": [block.to_dict() for block in spec.blocks],
            "research_question": (
                None if spec.research_question is None else spec.research_question.to_dict()
            ),
            "bootstrap_seed": spec.bootstrap_seed,
            "bootstrap_resamples": spec.bootstrap_resamples,
            "max_phases": spec.max_phases,
            "max_actions": spec.max_actions,
            "max_effects": spec.max_effects,
            "roles": None
            if spec.roles is None
            else {
                str(int(player)): role.value
                for player, role in sorted(spec.roles.items(), key=lambda item: int(item[0]))
            },
            "expected_skills": dict(sorted(expected.items())),
        },
        "content": {
            "version": content.version,
            "packages": [
                {"name": pin.name, "version": pin.version, "digest": pin.digest}
                for pin in content.packages
            ],
        },
        "status_totals": dict(sorted(status_totals.items())),
        "variants": variant_reports,
        "comparisons": comparisons,
        "paired_comparisons": paired_comparisons,
        "replay_verification": replay,
        "design": design,
        "evidence_layers": {
            "rule_facts": "accepted decisions, rule trace records and settled outcomes",
            "policy_estimates": (
                "policy_telemetry, rationale sources/fallback and decision links are "
                "policy-side annotations; trace locators, selected labels and legality "
                "are rule-trace facts joined only by decision_id"
            ),
            "descriptive_statistics": (
                "trace-first metrics, paired block-level primary estimates with block bootstrap "
                "intervals, and descriptive pooled strata"
                if spec.blocks
                else "trace-first metrics and paired fixed-seed differences"
            ),
            "hypotheses": (
                "none generated automatically; development results do not establish "
                "balance or strength"
            ),
        },
        "limitations": limitations,
    }


def _fmt(value: Any) -> str:
    if value is None:
        return "不可用"
    if isinstance(value, float):
        return f"{value:.3f}"
    return str(value)


def _fmt_marginal(value: Any) -> str:
    if value is None:
        return "不可用"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f"{float(value):+.3f}"
    return str(value)


def render_policy_experiment_markdown(report: Mapping[str, Any]) -> str:
    config = report["config"]
    blocks = config.get("blocks") or []
    lines = [
        f"# 策略对照开发实验：{report['experiment_id']}",
        "",
        "> 开发模式、未准入。策略理由/认知覆盖属于策略侧估计，不是规则事实或正式强度结论。",
        "",
        "## 固定配置",
        "",
    ]
    if blocks:
        question = config.get("research_question") or {}
        design = report.get("design", {})
        randomness = design.get("randomness", {})
        lines.extend(
            [
                f"- 场景块：{len(blocks)} 个独立合法身份/座次/阵容块；"
                f"种子：{', '.join(str(seed) for seed in config['seeds'])}",
                f"- 预算：`max_phases={config['max_phases']}`，"
                f"`max_actions={config['max_actions']}`，"
                f"`max_effects={config.get('max_effects', '未记录')}`",
                f"- 内容版本：`{report['content']['version']}`",
                f"- 研究问题：{question.get('question_id', '未声明')} — "
                f"{question.get('description', '')}",
                f"- 处理因子：`{question.get('factor', '未声明')}`；主指标："
                f"`{question.get('primary_metric', '未声明')}`；"
                f"配对键：`{design.get('pairing_key', 'block_id+seed')}`；"
                f"分析单位：{design.get('analysis_unit', '独立场景块')}",
                f"- 纳入规则：{question.get('inclusion_rule', '未声明')}",
                f"- 随机机制：{randomness.get('mechanism', '独立 seeded 随机源')}；"
                f"共同随机数耦合：{randomness.get('common_random_numbers', False)}；"
                "同一块配对共享身份/座次/阵容/种子与预算，"
                "但不保证不同决策后的随机路径一致。",
            ]
        )
    else:
        lines.extend(
            [
                f"- 种子：{', '.join(str(seed) for seed in config['seeds'])}",
                f"- 预算：`max_phases={config['max_phases']}`，"
                f"`max_actions={config['max_actions']}`，"
                f"`max_effects={config.get('max_effects', '未记录')}`",
                f"- 内容版本：`{report['content']['version']}`",
                f"- 八席：{', '.join(config['generals'])}",
            ]
        )
    lines.extend(
        [
            "",
            "## 策略版本、合法性与覆盖率",
            "",
            "| 变体 | 实际策略版本 | 正常终局 | capped | 失败 | 接受/拒绝决策 | "
            "认知覆盖 | 未覆盖 | fallback | 未知动作选择 | 未知动作类型 |",
            "| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | --- | ---: | --- |",
        ]
    )
    for name, variant in report["variants"].items():
        aggregate = variant["aggregate"]
        legality = aggregate["legality"]
        telemetry = aggregate["policy_telemetry"]
        coverage = None if telemetry["uncovered_rate"] is None else 1 - telemetry["uncovered_rate"]
        lines.append(
            f"| {name} | {', '.join(variant['policy_versions_observed'])} | "
            f"{aggregate['terminal_runs']} | {aggregate['capped_runs']} | "
            f"{aggregate['failed_runs']} | "
            f"{legality['accepted_decisions']}/{legality['rejected_decisions']} | "
            f"{_fmt(coverage)} | "
            f"{_fmt(telemetry['uncovered_rate'])} | {telemetry['fallback_counts']} | "
            f"{_fmt(telemetry['unknown_selected_rate'])} | "
            f"{telemetry['unknown_action_kind_counts']} |"
        )
    lines.extend(
        [
            "",
            "## 策略决策理由与证据定位",
            "",
            "> 决策上下文、公开选择标签、合法性与轨迹定位符来自规则轨迹；"
            "来源贡献、覆盖、fallback、选项评分边际与策略评估理由是策略侧标注，"
            "不能当作规则事实。",
            "",
        ]
    )
    for name, variant in report["variants"].items():
        telemetry = variant["aggregate"]["policy_telemetry"]
        groups = telemetry.get("rationale_groups", [])
        if not groups and not telemetry.get("trace_decision_links"):
            continue
        links = telemetry.get("trace_decision_links", {})
        lines.extend(
            [
                f"### `{name}`",
                "",
                f"- 已关联 telemetry/轨迹决策：{links.get('linked_decisions', 0)}/"
                f"{links.get('telemetry_decisions', 0)}；缺失轨迹记录 "
                f"{links.get('missing_trace_records', 0)}，轨迹决策无理由 "
                f"{links.get('trace_decisions_without_rationale', 0)}，选择标签不一致 "
                f"{links.get('selection_mismatches', 0)}。",
                "",
                "| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | "
                "有评分边际 / 平均边际 | 常见实际选择（标签×次数） |",
                "| --- | --- | --- | --- | ---: | --- | --- |",
            ]
        )
        for group in groups[:10]:
            sources = ", ".join(f"`{source}`" for source in group["sources"]) or "无"
            fallback = group["fallback"] or "无"
            labels = "；".join(
                f"{item['label']}×{item['count']}" for item in group["selected_labels"][:3]
            )
            lines.append(
                f"| `{group['context']}` | {group['covered']} | {sources} | "
                f"{fallback} | {group['count']} | "
                f"{group.get('scored_decisions', 0)}/{_fmt(group.get('mean_score_margin'))} | "
                f"{labels or '—'} |"
            )
        samples = [
            item for item in variant.get("rationale_samples", []) if item.get("trace") is not None
        ][:3]
        if samples:
            lines.extend(["", "- 策略轨迹定位样例："])
            for sample in samples:
                trace = sample["trace"]
                locator = trace["locator"]
                sources = ", ".join(f"`{source}`" for source in sample["sources"]) or "无"
                snapshot = sample.get("score_snapshot")
                if snapshot is None:
                    score_text = ""
                elif snapshot["runner_up_score"] is None:
                    score_text = f"；策略评分 {snapshot['selected_score']}（唯一选项）"
                else:
                    score_text = (
                        f"；策略评分 选中 {snapshot['selected_score']} / "
                        f"次优 {snapshot['runner_up_score']}，边际 "
                        f"{snapshot['score_margin']}（比较 {snapshot['compared_options']} 项）"
                    )
                gate = sample.get("response_gate")
                if gate is None:
                    gate_text = ""
                elif gate["mode"] == "cognition_threshold":
                    decision = "接受" if gate["accepted"] else "拒绝"
                    gate_text = (
                        f"；响应门槛：认知评分 {_fmt(gate['score'])} "
                        f"{'≥' if gate['accepted'] else '<'} 阈值 {_fmt(gate['threshold'])}"
                        f" → {decision}"
                    )
                else:
                    decision = "接受" if gate["accepted"] else "拒绝"
                    gate_text = f"；响应门槛：资源偏好 → {decision}"
                lines.append(
                    f"  - 种子 `{locator['seed']}`，玩家 {sample['player']}，decision "
                    f"`{locator['decision_id']}`，seq `{locator['seq']}`，event "
                    f"`{locator['event_id']}`，invocation `{locator['invocation_id']}`；"
                    f"`{sample['context']}` 选择「{trace['selected_label'] or '无'}」；"
                    f"来源 {sources}；fallback {sample['fallback'] or '无'}"
                    f"{score_text}{gate_text}。"
                )
                evidence = sample.get("cognition_evidence") or []
                if evidence:
                    shown = evidence[:3]
                    details = "；".join(
                        f"`{item['query_kind']}`←`{item['source']}` "
                        f"评分 {_fmt(item['score'])}（置信 {_fmt(item['confidence'])}）："
                        f"{item['reason'] or '无说明'}"
                        for item in shown
                    )
                    omitted = len(evidence) - len(shown)
                    suffix = f"；另有 {omitted} 项" if omitted > 0 else ""
                    lines.append(f"    - 策略评估：{details}{suffix}。")
        lines.append("")
    lines.extend(
        [
            "",
            "## 预算与截断诊断",
            "",
            "| 变体 | 停止原因 | capped 尾部事实（距最后交互阶段 / 之后决策） |",
            "| --- | --- | --- |",
        ]
    )
    for name, variant in report["variants"].items():
        termination = variant["trace_analysis"]["termination"]
        reasons = "; ".join(
            f"{status}:{reason}={count}"
            for status, counts in termination["stop_reason_counts"].items()
            for reason, count in counts.items()
        )
        capped_details = "; ".join(
            f"seed {row['seed']} {row['stop_reason'] or '未知'} "
            f"阶段 {row['phases_played']}/{row['phase_budget']} "
            f"尾段 {row['phases_since_last_interaction']} 阶段/"
            f"{row['decisions_after_last_interaction']} 决策"
            for row in termination["capped_runs"]
        )
        lines.append(f"| {name} | {reasons} | {capped_details or '无 capped'} |")
    lines.extend(
        [
            "",
            "- 截断尾段以固定交互事件集合衡量："
            + ", ".join(
                f"`{timing}`"
                for timing in report["variants"][next(iter(report["variants"]))]["trace_analysis"][
                    "termination"
                ]["definitions"]["interaction_event_timings"]
            )
            + "；只描述截止点附近的轨迹事实，不把 capped 当输赢，也不直接判定策略停滞。",
            "",
        ]
    )
    baseline_lines: list[str] = []
    win_rate_rows: list[str] = []
    win_rate_layers = [("role", "by_role"), ("seat", "by_seat")]
    if blocks or len(set(config["generals"])) > 1:
        win_rate_layers.append(("general", "by_general"))
    for name, variant in report["variants"].items():
        win_rates = variant["trace_analysis"]["win_rates"]
        baseline = win_rates.get("marginal_baseline", {})
        baseline_lines.append(
            f"- `{name}` 的边际胜率基线："
            f"{baseline.get('pooled_seat_wins', '不可用')}/"
            f"{baseline.get('pooled_seat_terminal_samples', '不可用')} = "
            f"{_fmt(baseline.get('win_rate'))}。"
        )
        for layer, layer_key in win_rate_layers:
            for key, row in win_rates[layer_key].items():
                interval = row["wilson_95"]
                bounds = (
                    f"{interval[0]:.3f}–{interval[1]:.3f}"
                    if isinstance(interval, list) and len(interval) == 2
                    else "不可用"
                )
                win_rate_rows.append(
                    f"| {name} | {layer} | {key} | {row['wins']} | {row['terminal_samples']} | "
                    f"{_fmt(row['win_rate'])} | {_fmt_marginal(row.get('marginal_win_rate'))} | "
                    f"{bounds} | {row['censored_samples_excluded']} |"
                )
    lines.extend(
        [
            "",
            "## 身份与座次分层终局胜率（仅决胜终局；capped/平局/失败不计为输赢）",
            "",
            *(
                [
                    "> 场景块实验的胜率表仅为轨迹描述的池化分层，不把同局多个座位当作独立样本；"
                    "主指标推断见下方块级配对分析。",
                    "",
                ]
                if blocks
                else []
            ),
            "边际胜率以每个变体在所有决胜终局中的座次级池化胜率为基线；"
            "每个决胜终局的每个座位贡献一胜或一负观测，capped、平局和失败均不纳入。",
            "",
            *baseline_lines,
            "",
            "| 变体 | 分层 | 键 | 胜场 | 决胜终局样本 | 胜率 | 边际胜率 | "
            "Wilson 95% | capped 排除 |",
            "| --- | --- | --- | ---: | ---: | ---: | ---: | --- | ---: |",
            *win_rate_rows,
        ]
    )
    lines.extend(["", "## 技能与认知使用观测", ""])
    for skill in config["expected_skills"]:
        lines.extend(
            [
                f"### `{skill}`",
                "",
                "| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | "
                "规则效果(应用/撤销/终存) | 当前体力增/减 | 体力上限增/减 |",
                "| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |",
            ]
        )
        for name, variant in report["variants"].items():
            skill_data = variant["trace_analysis"]["skills"].get(skill)
            if skill_data is None:
                continue
            funnel = skill_data["funnel"]
            effects = skill_data["rule_effects"]
            direct = skill_data["direct_effects"]
            health_pair = (
                f"{direct['health_gained']}/{direct['health_lost']}"
                if "health_gained" in direct and "health_lost" in direct
                else "不可用"
            )
            max_health_pair = (
                f"{direct['max_health_gained']}/{direct['max_health_lost']}"
                if "max_health_gained" in direct and "max_health_lost" in direct
                else "不可用"
            )
            lines.append(
                f"| {name} | {funnel['opportunities']['value']} | "
                f"{funnel['offer_decisions']['value']} | "
                f"{funnel['conversion_offer_decisions']['value']} | "
                f"{funnel['conversion_actions_offered']['value']} | "
                f"{funnel['virtual_card_commits']['value']} | "
                f"{effects['applied']}/{effects['revoked']}/{effects['active_at_end']} | "
                f"{health_pair} | {max_health_pair} |"
            )
    lines.extend(
        [
            "",
            "## Trace-first 摘要与配对差异",
            "",
        ]
    )
    for name, variant in report["variants"].items():
        analysis = variant["trace_analysis"]
        progress = variant["aggregate"]["progress"]
        resources = analysis["resources"]
        targeting = analysis["targeting_and_responses"]["target_selections"]
        responses = analysis["targeting_and_responses"]["responses"]
        complexity = analysis["complexity"]["aggregate"]
        lines.append(
            f"- `{name}`：平均阶段/回合/行动 "
            f"{_fmt(progress['phases_played'])}/{_fmt(progress['turns_started'])}/"
            f"{_fmt(progress['actions_taken'])}；牌移动 {resources['card_moves']['total_moves']}，"
            f"摸牌 {resources['draws']['total_cards']}，其他目标选择 "
            f"{targeting['total_other_targets']}，响应接受率 "
            f"{_fmt(responses['accepted_rate'])}，平均决策 "
            f"{_fmt(complexity['decisions']['mean'])}，平均嵌套 resolution 深度 "
            f"{_fmt(complexity['max_resolution_depth']['mean'])}。"
        )
    for name, comparison in report["comparisons"].items():
        lines.extend(
            [
                "",
                f"### `{comparison['baseline']}` → `{name}`",
                "",
                f"- 成功配对种子：{comparison['paired_successful_seeds']}；"
                f"双方正常终局配对：{comparison['paired_terminal_seeds']}；"
                f"同终局胜者：{comparison['terminal_winner_agreement']['same_winner_runs']}/"
                f"{comparison['terminal_winner_agreement']['paired_terminal_runs']}。",
                f"- 状态变化：{comparison['status_changes'] or '无'}",
                f"- 行动数差异：{comparison['progress_metric_differences']['actions_taken']}",
            ]
        )
        resources = comparison["trace_metric_differences"]["resources"]
        targeting = comparison["trace_metric_differences"]["targeting_and_responses"]
        lines.append(
            "- 资源/行为配对差合计："
            f"牌移动 {_fmt(resources['card_moves_total']['total_difference'])}，"
            f"摸牌 {_fmt(resources['cards_drawn_total']['total_difference'])}，"
            f"伤害 {_fmt(resources['damage_total']['total_difference'])}，"
            f"治疗 {_fmt(resources['healing_total']['total_difference'])}，"
            f"其他目标 {_fmt(targeting['other_targets_total']['total_difference'])}，"
            f"接受响应 {_fmt(targeting['responses_accepted']['total_difference'])}"
            "（仅观察时域，不作因果或终局结论）。"
        )
        for skill, metrics in comparison["skill_metric_differences"].items():
            conversion = metrics["conversion_offer_decisions"]
            commits = metrics["virtual_card_commits"]
            lines.append(
                f"- `{skill}` 转化决策配对差合计 {_fmt(conversion['total_difference'])}，"
                f"虚拟牌提交配对差合计 {_fmt(commits['total_difference'])}。"
            )
    if not report["comparisons"]:
        lines.append("- 未指定基线，无配对差异。")
    paired_comparisons = report.get("paired_comparisons", [])
    if paired_comparisons:
        lines.extend(
            [
                "",
                "## 指定消融配对汇总",
                "",
                "| 基线 | 对照 | 成功配对种子 | 双方终局配对 | 同终局胜者 | "
                "行动数差合计 | 状态变化种子 |",
                "| --- | --- | --- | --- | --- | ---: | --- |",
            ]
        )
        for comparison in paired_comparisons:
            winner = comparison["terminal_winner_agreement"]
            lines.append(
                f"| `{comparison['baseline']}` | `{comparison['treatment']}` | "
                f"{comparison['paired_successful_seeds']} | "
                f"{comparison['paired_terminal_seeds']} | "
                f"{winner['same_winner_runs']}/{winner['paired_terminal_runs']} | "
                f"{comparison['progress_metric_differences']['actions_taken']['sum']} | "
                f"{list(comparison['status_changes']) or '无'} |"
            )
        lines.append(
            "- 各配对仅在相同场景块/种子、内容、角色座次和预算下比较；状态变化和差异只作开发诊断，"
            "不把 capped/failed 当胜负，也不构成正式强度结论。"
        )
    primary_comparisons = [
        comparison
        for comparison in paired_comparisons
        if isinstance(comparison.get("block_primary_analysis"), dict)
    ]
    if not primary_comparisons:
        primary_comparisons = [
            comparison
            for comparison in report["comparisons"].values()
            if isinstance(comparison.get("block_primary_analysis"), dict)
        ]
    if primary_comparisons:
        lines.extend(
            [
                "",
                "## 场景块主指标配对分析",
                "",
                "> 每个独立场景块只贡献一个焦点座位的主指标结果；区间为对完整配对块重采样的 "
                "bootstrap 95% 区间。capped、失败、平局与未分类终局不计为赢输，"
                "最坏/最好界覆盖全部计划块并只用于截断敏感性。",
                "",
            ]
        )
        for comparison in primary_comparisons:
            analysis = comparison["block_primary_analysis"]
            ci = analysis["paired_ci_95"]
            ci_text = (
                "不可用"
                if not isinstance(ci, list) or len(ci) != 2
                else f"{_fmt_marginal(ci[0])} 至 {_fmt_marginal(ci[1])}"
            )
            baseline_terminal = analysis["terminal_probability"]["baseline"]
            treatment_terminal = analysis["terminal_probability"]["treatment"]
            lines.extend(
                [
                    f"### `{analysis['baseline']}` → `{analysis['treatment']}`",
                    "",
                    f"- 计划块 {analysis['planned_blocks']}；完整主指标配对 "
                    f"{analysis['complete_primary_pairs']}；平局块 {analysis['draw_pairs']}；"
                    f"capped 块 {analysis['capped_pairs']}；失败块 {analysis['failed_pairs']}；"
                    f"缺失/截断/失败敏感性块 {analysis['censored_pairs']}。",
                    f"- 正常终局概率（以全部计划块为分母）：基线 "
                    f"{baseline_terminal['terminal_blocks']}/{baseline_terminal['planned_blocks']}"
                    f"={_fmt(baseline_terminal['probability'])}，处理 "
                    f"{treatment_terminal['terminal_blocks']}/{treatment_terminal['planned_blocks']}"
                    f"={_fmt(treatment_terminal['probability'])}；状态分布："
                    f"基线 {analysis['status_counts']['baseline']}，"
                    f"处理 {analysis['status_counts']['treatment']}。",
                    f"- 完整配对中，基线焦点座位胜 {analysis['baseline_wins']}，处理胜 "
                    f"{analysis['treatment_wins']}；处理独胜块 "
                    f"{analysis['treatment_only_win_blocks']}，基线独胜块 "
                    f"{analysis['control_only_win_blocks']}，同结果块 "
                    f"{analysis['tied_complete_blocks']}。",
                    f"- 平均配对差（处理 - 基线）："
                    f"{_fmt_marginal(analysis['mean_paired_difference'])}；"
                    f"块级 bootstrap 95% 区间 {ci_text}；"
                    f"全部计划块最坏/最好界 "
                    f"{_fmt_marginal(analysis['worst_case_mean_difference_all_planned'])} 至 "
                    f"{_fmt_marginal(analysis['best_case_mean_difference_all_planned'])} "
                    f"（bootstrap seed {analysis['bootstrap']['seed']}，"
                    f"{analysis['bootstrap']['resamples']} 次）。",
                    "",
                    "| 分层 | 键 | 计划块 | 完整配对 | 基线胜 | 处理胜 | 平均配对差 | "
                    "bootstrap 95% |",
                    "| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
                ]
            )
            for dimension, label in (
                ("focus_role", "焦点身份"),
                ("focus_general", "焦点武将"),
            ):
                for key, row in analysis["strata"][dimension].items():
                    stratum_ci = row["paired_ci_95"]
                    stratum_ci_text = (
                        "不可用"
                        if not isinstance(stratum_ci, list) or len(stratum_ci) != 2
                        else f"{_fmt_marginal(stratum_ci[0])} 至 {_fmt_marginal(stratum_ci[1])}"
                    )
                    lines.append(
                        f"| {label} | {key} | {row['planned_blocks']} | "
                        f"{row['complete_primary_pairs']} | {row['baseline_wins']} | "
                        f"{row['treatment_wins']} | "
                        f"{_fmt_marginal(row['mean_paired_difference'])} | {stratum_ci_text} |"
                    )
            lines.extend(
                [
                    "",
                    "| 场景块 | Seed | 焦点座位/身份/武将 | 基线状态/值 | 处理状态/值 | 配对差 |",
                    "| --- | ---: | --- | --- | --- | ---: |",
                ]
            )
            for row in analysis["blocks"]:
                base = row["baseline"]
                treat = row["treatment"]
                lines.append(
                    f"| `{row['block_id']}` | {row['seed']} | "
                    f"{row['focus_seat']}/{row['focus_role']}/{row['focus_general']} | "
                    f"{base['status']}/{_fmt(base['primary_value'])} | "
                    f"{treat['status']}/{_fmt(treat['primary_value'])} | "
                    f"{_fmt_marginal(row['difference'])} |"
                )
            lines.extend(
                [
                    "",
                    "- 每块的 `game_id`、`trace_path`、实际策略版本、原始主指标理由与 allocation "
                    "保留在 JSON 的 `block_primary_analysis.blocks` 中，"
                    "可回查对应轨迹与 decision/event 定位符。",
                ]
            )
    replay = report.get("replay_verification")
    if isinstance(replay, dict):
        replay_block = f"（场景块 `{replay['block_id']}`）" if "block_id" in replay else ""
        lines.extend(
            [
                "",
                "## 重放验证",
                "",
                f"- 种子 `{replay['seed']}`{replay_block}：每个变体均从开局真实重执行并逐记录一致："
                + ", ".join(
                    f"{name}={data['consistent']}" for name, data in replay["variants"].items()
                ),
            ]
        )
    lines.extend(["", "## 限制", ""])
    lines.extend(f"- {item}" for item in report["limitations"])
    lines.append("")
    return "\n".join(lines)


def write_policy_experiment_report(
    report: Mapping[str, Any], *, json_path: Path, markdown_path: Path
) -> None:
    json_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    markdown_path.write_text(
        render_policy_experiment_markdown(report),
        encoding="utf-8",
    )


__all__ = [
    "POLICY_EXPERIMENT_SCHEMA",
    "PolicyExperimentSpec",
    "PolicyVariant",
    "ResearchQuestion",
    "ScenarioBlock",
    "balanced_identity_blocks",
    "render_policy_experiment_markdown",
    "run_policy_experiment",
    "summarize_policy_telemetry",
    "write_policy_experiment_report",
]
