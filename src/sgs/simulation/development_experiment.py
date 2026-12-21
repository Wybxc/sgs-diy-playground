"""Reproducible multi-variant development experiments over natural games.

The composer runs the same eight-seat production setup, policy, budget, seeds
and roles for each content variant, analyzes every trace independently, and
reports paired observed differences. It never labels development output as
formal strength evidence and keeps capped, terminal and failed runs separate.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sgs.contracts.ids import PlayerId, SkillId
from sgs.rules.identity import Role
from sgs.rules.sdk import ContentBundle
from sgs.simulation.development_diagnostics import (
    DIAGNOSTIC_SCHEMA,
    SkillMode,
    TraceDiagnostic,
    analyze_trace,
)
from sgs.simulation.production import (
    DEFAULT_MAX_EFFECTS,
    BuiltinPolicy,
    DevelopmentConfig,
    run_development_game,
)
from sgs.trace.serde import document_to_json

from .provenance import implementation_provenance

EXPERIMENT_SCHEMA = "sgs.development-experiment/1"
_SUCCESS_STATUSES = frozenset({"capped", "development-terminal"})
_COMPARED_METRICS = (
    "opportunities",
    "offer_decisions",
    "conversion_offer_decisions",
    "conversion_actions_offered",
    "virtual_card_commits",
    "committed",
    "declined",
    "completed",
    "failed",
    "decision_rejections",
    "rule_effects_applied",
    "rule_effects_revoked",
    "rule_effects_active_at_end",
    "cards_moved_to_discard",
    "cards_drawn",
    "heal_events",
    "health_recovered",
)


@dataclass(frozen=True, slots=True)
class ExperimentVariant:
    name: str
    content: ContentBundle
    extension_sources: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("experiment variant needs a non-empty name")
        if not isinstance(self.content, ContentBundle):
            raise TypeError("experiment variant content must be a ContentBundle")


@dataclass(frozen=True, slots=True)
class ExperimentSpec:
    experiment_id: str
    seeds: tuple[int, ...]
    generals: tuple[str, ...]
    skill_modes: Mapping[SkillId | str, SkillMode]
    max_phases: int = 96
    max_actions: int = 600
    max_effects: int = DEFAULT_MAX_EFFECTS
    policy: BuiltinPolicy = "structured"
    roles: Mapping[PlayerId, Role] | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.experiment_id, str) or not self.experiment_id.strip():
            raise ValueError("experiment_id must be a non-empty string")
        if not self.seeds:
            raise ValueError("an experiment needs at least one seed")
        if not all(isinstance(seed, int) and not isinstance(seed, bool) for seed in self.seeds):
            raise ValueError("experiment seeds must be integers")
        if len(self.seeds) != len(set(self.seeds)):
            raise ValueError("experiment seeds must be unique")


def _metric_value(skill_diag: Mapping[str, Any], metric: str) -> int | None:
    if metric == "opportunities":
        value = skill_diag.get("opportunities")
        return value if isinstance(value, int) and not isinstance(value, bool) else None
    if metric in {
        "offer_decisions",
        "conversion_offer_decisions",
        "conversion_actions_offered",
        "virtual_card_commits",
        "committed",
        "declined",
        "completed",
        "failed",
        "decision_rejections",
        "rule_effects_applied",
        "rule_effects_revoked",
        "rule_effects_active_at_end",
    }:
        value = skill_diag.get(metric)
        return value if isinstance(value, int) and not isinstance(value, bool) else None
    effects = skill_diag.get("direct_effects")
    if isinstance(effects, dict):
        value = effects.get(metric)
        return value if isinstance(value, int) and not isinstance(value, bool) else None
    return None


def _owner_endpoint_summary(entries: list[dict[str, Any]]) -> dict[str, Any]:
    by_status: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        diagnostic = entry["diagnostic"]
        if diagnostic["metrics_status"] != "observed":
            continue
        owners = diagnostic["owners_final"]
        if owners:
            by_status.setdefault(entry["status"], []).extend(owners)
    result: dict[str, Any] = {}
    for status, owners in sorted(by_status.items()):
        alive_known = [item for item in owners if isinstance(item.get("alive"), bool)]
        health_known = [
            item["health"]
            for item in owners
            if isinstance(item.get("health"), int) and not isinstance(item.get("health"), bool)
        ]
        hands = [
            item["hand_count"]
            for item in owners
            if isinstance(item.get("hand_count"), int)
            and not isinstance(item.get("hand_count"), bool)
        ]
        equipment = [
            item["equipment_count"]
            for item in owners
            if isinstance(item.get("equipment_count"), int)
            and not isinstance(item.get("equipment_count"), bool)
        ]
        result[status] = {
            "owner_observations": len(owners),
            "owner_final_alive_rate": (
                sum(1 for item in alive_known if item["alive"]) / len(alive_known)
                if alive_known
                else None
            ),
            "owner_final_mean_health": (
                sum(health_known) / len(health_known) if health_known else None
            ),
            "owner_final_mean_hand_count": (sum(hands) / len(hands) if hands else None),
            "owner_final_mean_equipment_count": (
                sum(equipment) / len(equipment) if equipment else None
            ),
            "endpoint_censored": status == "capped",
        }
    return result


def _aggregate_variant(
    entries: list[dict[str, Any]], skill_names: tuple[str, ...]
) -> dict[str, Any]:
    statuses = Counter(entry["status"] for entry in entries)
    analyzed = [entry for entry in entries if entry["diagnostic"]["metrics_status"] == "observed"]
    skill_aggregates: dict[str, Any] = {}
    for skill in skill_names:
        values: dict[str, int] = {metric: 0 for metric in _COMPARED_METRICS}
        observed_metric_counts: Counter[str] = Counter()
        runs_with_opportunities = 0
        for entry in analyzed:
            skill_diag = next(
                (item for item in entry["diagnostic"]["skills"] if item["skill"] == skill),
                None,
            )
            if skill_diag is None:
                continue
            for metric in _COMPARED_METRICS:
                value = _metric_value(skill_diag, metric)
                if value is not None:
                    values[metric] += value
                    observed_metric_counts[metric] += 1
            opportunities = _metric_value(skill_diag, "opportunities")
            if opportunities is not None and opportunities > 0:
                runs_with_opportunities += 1
        opportunities_total = values["opportunities"]
        committed_total = values["committed"]
        completed_total = values["completed"]
        skill_aggregates[skill] = {
            **values,
            "analyzed_runs_with_skill_observation": observed_metric_counts["opportunities"],
            "runs_with_opportunities": runs_with_opportunities,
            "ratios": {
                "committed_per_opportunity": (
                    committed_total / opportunities_total if opportunities_total > 0 else None
                ),
                "completed_per_committed": (
                    completed_total / committed_total if committed_total > 0 else None
                ),
                "health_recovered_per_opportunity": (
                    values["health_recovered"] / opportunities_total
                    if opportunities_total > 0
                    else None
                ),
            },
        }
    anomaly_counts = Counter(
        anomaly["kind"] for entry in entries for anomaly in entry["diagnostic"]["anomalies"]
    )
    terminal_runs = statuses["development-terminal"]
    victory_runs = sum(
        1
        for entry in entries
        if entry["status"] == "development-terminal" and entry["diagnostic"]["victory"] is not None
    )
    capped_stop_reasons: Counter[str] = Counter()
    progress_sums = Counter[str]()
    for entry in analyzed:
        outcome = entry.get("outcome")
        if not isinstance(outcome, dict):
            continue
        for key in ("phases_played", "turns_started", "actions_taken"):
            value = outcome.get(key)
            if isinstance(value, int) and not isinstance(value, bool):
                progress_sums[key] += value
        if entry["status"] == "capped":
            stop_reason = outcome.get("stop_reason")
            if isinstance(stop_reason, str):
                capped_stop_reasons[stop_reason] += 1
    analyzed_count = len(analyzed)
    return {
        "status_counts": dict(sorted(statuses.items())),
        "runs": len(entries),
        "analyzed_runs": len(analyzed),
        "failed_runs": sum(
            count for status, count in statuses.items() if status not in _SUCCESS_STATUSES
        ),
        "terminal_runs": terminal_runs,
        "identity_victory_runs": victory_runs,
        "terminal_identity_victory_rate": (
            victory_runs / terminal_runs if terminal_runs > 0 else None
        ),
        "capped_runs": statuses["capped"],
        "capped_stop_reasons": dict(sorted(capped_stop_reasons.items())),
        "progress": {
            "mean_phases_played": (
                progress_sums["phases_played"] / analyzed_count if analyzed_count else None
            ),
            "mean_turns_started": (
                progress_sums["turns_started"] / analyzed_count if analyzed_count else None
            ),
            "mean_actions_taken": (
                progress_sums["actions_taken"] / analyzed_count if analyzed_count else None
            ),
        },
        "skills": skill_aggregates,
        "owner_endpoints_by_status": _owner_endpoint_summary(entries),
        "anomaly_counts": dict(sorted(anomaly_counts.items())),
    }


def _paired_comparison(
    baseline_name: str,
    treatment_name: str,
    baseline_entries: list[dict[str, Any]],
    treatment_entries: list[dict[str, Any]],
    skill_names: tuple[str, ...],
) -> dict[str, Any]:
    baseline_by_seed = {entry["seed"]: entry for entry in baseline_entries}
    treatment_by_seed = {entry["seed"]: entry for entry in treatment_entries}
    paired_seeds = sorted(set(baseline_by_seed) & set(treatment_by_seed))
    paired_successful = [
        seed
        for seed in paired_seeds
        if baseline_by_seed[seed]["diagnostic"]["metrics_status"] == "observed"
        and treatment_by_seed[seed]["diagnostic"]["metrics_status"] == "observed"
    ]
    paired_censored = [
        seed
        for seed in paired_successful
        if baseline_by_seed[seed]["diagnostic"]["endpoint_censored"]
        or treatment_by_seed[seed]["diagnostic"]["endpoint_censored"]
    ]
    skill_comparisons: dict[str, Any] = {}
    for skill in skill_names:
        skill_comparisons[skill] = {}
        for metric in _COMPARED_METRICS:
            paired_differences: dict[str, int] = {}
            metric_observed = True
            for seed in paired_successful:
                base_diag = next(
                    (
                        item
                        for item in baseline_by_seed[seed]["diagnostic"]["skills"]
                        if item["skill"] == skill
                    ),
                    None,
                )
                treat_diag = next(
                    (
                        item
                        for item in treatment_by_seed[seed]["diagnostic"]["skills"]
                        if item["skill"] == skill
                    ),
                    None,
                )
                base_value = None if base_diag is None else _metric_value(base_diag, metric)
                treat_value = None if treat_diag is None else _metric_value(treat_diag, metric)
                if base_value is None or treat_value is None:
                    metric_observed = False
                    break
                paired_differences[str(seed)] = treat_value - base_value
            if metric_observed:
                values = tuple(paired_differences.values())
            else:
                paired_differences = {}
                values = ()
            skill_comparisons[skill][metric] = {
                "paired_differences": paired_differences,
                "total_difference": sum(values) if values else None,
                "positive_seeds": sum(1 for value in values if value > 0),
                "zero_seeds": sum(1 for value in values if value == 0),
                "negative_seeds": sum(1 for value in values if value < 0),
                "metric_observed_for_all_pairs": metric_observed and bool(paired_successful),
            }

    endpoint_comparisons: dict[str, Any] = {}
    for metric in (
        "owner_final_alive_rate",
        "owner_final_mean_health",
        "owner_final_mean_hand_count",
        "owner_final_mean_equipment_count",
    ):
        differences: dict[str, float] = {}
        for seed in paired_successful:
            base_ep = baseline_by_seed[seed]["diagnostic"]["owner_endpoints_flat"]
            treat_ep = treatment_by_seed[seed]["diagnostic"]["owner_endpoints_flat"]
            base_value = base_ep.get(metric)
            treat_value = treat_ep.get(metric)
            if isinstance(base_value, (int, float)) and isinstance(treat_value, (int, float)):
                differences[str(seed)] = float(treat_value) - float(base_value)
        values = tuple(differences.values())
        endpoint_comparisons[metric] = {
            "paired_differences": differences,
            "mean_difference": sum(values) / len(values) if values else None,
            "pair_count": len(values),
            "censored_seeds": paired_censored,
            "endpoint_censored_when_capped": True,
        }
    return {
        "baseline": baseline_name,
        "treatment": treatment_name,
        "paired_seeds": paired_seeds,
        "paired_successful_seeds": paired_successful,
        "paired_censored_seeds": paired_censored,
        "skill_metrics": skill_comparisons,
        "endpoint_metrics": endpoint_comparisons,
        "interpretation": (
            "paired observed differences in named development variants; capped endpoints "
            "are censored, and these values are not counterfactual person-level returns "
            "or admitted formal strength evidence"
        ),
    }


def run_development_experiment(
    spec: ExperimentSpec,
    variants: tuple[ExperimentVariant, ...],
    *,
    trace_dir: Path | None = None,
    baseline: str | None = None,
    treatment: str | None = None,
) -> dict[str, Any]:
    """Run every variant over identical seeds and return a JSON-ready report."""

    if not variants:
        raise ValueError("an experiment needs at least one variant")
    names = [variant.name for variant in variants]
    if len(names) != len(set(names)):
        raise ValueError("experiment variant names must be unique")
    skill_names = tuple(sorted(str(skill) for skill in spec.skill_modes))
    if baseline is not None and baseline not in names:
        raise ValueError(f"unknown baseline variant {baseline!r}")
    if treatment is not None and treatment not in names:
        raise ValueError(f"unknown treatment variant {treatment!r}")

    entries_by_variant: dict[str, list[dict[str, Any]]] = {}
    variant_reports: dict[str, Any] = {}
    for variant in variants:
        entries: list[dict[str, Any]] = []
        for seed in spec.seeds:
            config = DevelopmentConfig(
                seed=seed,
                game_id=f"{spec.experiment_id}-{variant.name}-{seed}",
                max_phases=spec.max_phases,
                max_actions=spec.max_actions,
                max_effects=spec.max_effects,
                roles=spec.roles,
                policy=spec.policy,
                generals=spec.generals,
            )
            run = run_development_game(config, content=variant.content)
            diagnostic = analyze_trace(run.trace, expected_skills=spec.skill_modes)
            trace_path: str | None = None
            if trace_dir is not None:
                path = trace_dir / variant.name / f"{seed}.trace.json"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(document_to_json(run.trace, indent=2), encoding="utf-8")
                trace_path = str(path)
            entries.append(
                {
                    "seed": seed,
                    "game_id": run.trace.game_id,
                    "status": run.status,
                    "error": run.error,
                    "rules_version": run.trace.rules_version,
                    "policies": dict(run.trace.policies),
                    "general_ids": run.trace.scenario.get("general_ids"),
                    "trace_path": trace_path,
                    "outcome": run.trace.outcome,
                    "diagnostic": _diagnostic_with_flat_endpoint(diagnostic),
                }
            )
        entries_by_variant[variant.name] = entries
        variant_reports[variant.name] = {
            "content": {
                "version": variant.content.version,
                "packages": [
                    {"name": pin.name, "version": pin.version, "digest": pin.digest}
                    for pin in variant.content.packages
                ],
            },
            "extension_sources": list(variant.extension_sources),
            "aggregate": _aggregate_variant(entries, skill_names),
            "runs": entries,
        }

    comparison: dict[str, Any] | None = None
    if baseline is not None and treatment is not None:
        comparison = _paired_comparison(
            baseline,
            treatment,
            entries_by_variant[baseline],
            entries_by_variant[treatment],
            skill_names,
        )

    status_counts = Counter(
        entry["status"] for entries in entries_by_variant.values() for entry in entries
    )
    limitations = [
        "development-only experiment; not admitted by the formal rules coverage gate",
        "direct effects and paired deltas are observed associations within these scenarios, "
        "not proof of formal correctness or optimized strength",
    ]
    if status_counts["capped"]:
        limitations.append(
            f"{status_counts['capped']} run(s) stopped at the configured budget; "
            "their final health/alive/victory endpoints are censored and excluded from "
            "the terminal identity-victory rate"
        )
    failed = sum(
        count for status, count in status_counts.items() if status not in _SUCCESS_STATUSES
    )
    if failed:
        limitations.append(
            f"{failed} failed run(s) are reported separately and excluded from metric sums"
        )
    active_at_end = sum(
        count
        for variant in variant_reports.values()
        for skill in variant["aggregate"]["skills"].values()
        for count in (skill.get("rule_effects_active_at_end", 0),)
        if isinstance(count, int) and not isinstance(count, bool)
    )
    if active_at_end:
        limitations.append(
            f"{active_at_end} skill-attributed persistent rule effect(s) remained active in "
            "final snapshots; closed settlement cannot match them again"
        )
    return {
        "schema": EXPERIMENT_SCHEMA,
        "diagnostic_schema": DIAGNOSTIC_SCHEMA,
        "provenance": implementation_provenance(),
        "experiment_id": spec.experiment_id,
        "mode": "development-not-admitted",
        "admitted": False,
        "config": {
            "seeds": list(spec.seeds),
            "generals": list(spec.generals),
            "max_phases": spec.max_phases,
            "max_actions": spec.max_actions,
            "max_effects": spec.max_effects,
            "policy": spec.policy,
            "roles": None
            if spec.roles is None
            else {
                str(int(player)): role.value
                for player, role in sorted(spec.roles.items(), key=lambda item: int(item[0]))
            },
            "skill_modes": {
                str(skill): mode for skill, mode in sorted(spec.skill_modes.items(), key=str)
            },
        },
        "metric_definitions": {
            "opportunities": "active: unique eligible play phases with an observed offer; "
            "trigger: explicit InvocationRecord opportunity",
            "offer_decisions": "decisions where an active action or converted card action "
            "attributed to the skill was offered",
            "conversion_offer_decisions": "decisions that offered at least one converted-card "
            "action attributed to the skill",
            "conversion_actions_offered": "total converted-card action options attributed to "
            "the skill across observed decisions",
            "virtual_card_commits": "skill-attributed card_committed events with virtual=true",
            "committed": "InvocationRecord committed stages",
            "declined": "InvocationRecord declined stages",
            "completed": "InvocationRecord completed handler returns",
            "failed": "InvocationRecord failed handler returns",
            "decision_rejections": "skill-attributed decisions rejected by the engine",
            "rule_effects_applied": "skill-attributed RuleEffectRecord applied operations",
            "rule_effects_revoked": "skill-attributed RuleEffectRecord revoked operations",
            "rule_effects_active_at_end": "skill-attributed persistent effects active in the "
            "final trace snapshot; terminal closure prevents further matching",
            "cards_moved_to_discard": "skill-attributed cards_moved events targeting discard",
            "cards_drawn": "skill-attributed cards_drawn count payload",
            "heal_events": "skill-attributed healed events",
            "health_recovered": "sum of recovered values on skill-attributed healed events",
            "terminal_identity_victory_rate": "identity-victory runs divided by "
            "development-terminal runs; null when no terminal run exists",
            "progress": "mean phases/turns/actions actually executed in analyzed runs; "
            "capped_stop_reasons distinguishes max_phases, max_actions and max_effects cuts",
        },
        "variants": variant_reports,
        "comparison": comparison,
        "limitations": limitations,
    }


def _diagnostic_with_flat_endpoint(diagnostic: TraceDiagnostic) -> dict[str, Any]:
    data = diagnostic.to_dict()
    owners = diagnostic.owners_final
    alive = [item for item in owners if isinstance(item.alive, bool)]
    health = [item.health for item in owners if isinstance(item.health, int)]
    hands = [item.hand_count for item in owners if isinstance(item.hand_count, int)]
    equipment = [item.equipment_count for item in owners if isinstance(item.equipment_count, int)]
    data["owner_endpoints_flat"] = {
        "owner_final_alive_rate": (
            sum(1 for item in alive if item.alive) / len(alive) if alive else None
        ),
        "owner_final_mean_health": sum(health) / len(health) if health else None,
        "owner_final_mean_hand_count": sum(hands) / len(hands) if hands else None,
        "owner_final_mean_equipment_count": (
            sum(equipment) / len(equipment) if equipment else None
        ),
    }
    return data


def write_experiment_report(
    report: Mapping[str, Any], *, json_path: Path, markdown_path: Path
) -> None:
    """Write the same report as machine-readable JSON and readable Markdown."""

    json_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    markdown_path.write_text(render_experiment_markdown(report), encoding="utf-8")


def _fmt(value: Any) -> str:
    if value is None:
        return "不可用"
    if isinstance(value, float):
        return f"{value:.3f}"
    return str(value)


def render_experiment_markdown(report: Mapping[str, Any]) -> str:
    """Render a concise human-readable summary from the machine JSON report."""

    config = report["config"]
    variants = report["variants"]
    lines = [
        f"# 开发实验摘要：{report['experiment_id']}",
        "",
        "> 开发模拟结果，未通过正式规则覆盖门禁；不是正式强度结论。"
        "发现与直接效果不等同于反事实边际收益。",
        "",
        "## 实验配置",
        "",
        f"- 种子：{', '.join(str(seed) for seed in config['seeds'])}",
        f"- 策略：`{config['policy']}`",
        f"- 预算：`max_phases={config['max_phases']}`，`max_actions={config['max_actions']}`，"
        f"`max_effects={config.get('max_effects', '未记录')}`",
        f"- 八席武将：{', '.join(config['generals'])}",
        "",
        "## 内容版本与运行状态",
        "",
        "| 变体 | 内容版本 | capped | terminal | invalid-policy | "
        "rule-violation | simulation-error |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, variant in variants.items():
        aggregate = variant["aggregate"]
        statuses = aggregate["status_counts"]
        lines.append(
            f"| {name} | `{variant['content']['version']}` | "
            f"{statuses.get('capped', 0)} | {statuses.get('development-terminal', 0)} | "
            f"{statuses.get('invalid-policy', 0)} | {statuses.get('rule-violation', 0)} | "
            f"{statuses.get('simulation-error', 0)} |"
        )
    failed_runs = [
        (name, run)
        for name, variant in variants.items()
        for run in variant["runs"]
        if run["status"] not in {"capped", "development-terminal"}
    ]
    if failed_runs:
        lines.extend(
            [
                "",
                "### 失败运行（不计入能力与端点汇总）",
                "",
                "| 变体 | 种子 | 状态 | 错误 | 轨迹 |",
                "| --- | ---: | --- | --- | --- |",
            ]
        )
        for name, run in failed_runs:
            lines.append(
                f"| {name} | {run['seed']} | `{run['status']}` | "
                f"{str(run['error']).replace('|', '/')} | {run['trace_path'] or '未写出'} |"
            )
    lines.extend(["", "## 能力观测与直接效果", ""])
    for skill, mode in config["skill_modes"].items():
        lines.extend(
            [
                f"### `{skill}`（{mode}）",
                "",
                "| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | committed | completed | failed | "
                "拒绝决策 | 规则效果(应用/撤销/终存) | 弃置牌 | 摸牌 | 治疗次数 | 回复体力 |",
                "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | "
                "---: | ---: | ---: | ---: |",
            ]
        )
        for name, variant in variants.items():
            skill_data = variant["aggregate"]["skills"].get(skill)
            if skill_data is None:
                continue
            lines.append(
                f"| {name} | {skill_data['opportunities']} | {skill_data['offer_decisions']} | "
                f"{skill_data['conversion_offer_decisions']} | "
                f"{skill_data['conversion_actions_offered']} | "
                f"{skill_data['committed']} | {skill_data['completed']} | "
                f"{skill_data['failed']} | {skill_data['decision_rejections']} | "
                f"{skill_data['rule_effects_applied']}/"
                f"{skill_data['rule_effects_revoked']}/"
                f"{skill_data['rule_effects_active_at_end']} | "
                f"{skill_data['cards_moved_to_discard']} | {skill_data['cards_drawn']} | "
                f"{skill_data['heal_events']} | {skill_data['health_recovered']} |"
            )
        lines.append("")

    comparison = report.get("comparison")
    if isinstance(comparison, dict):
        lines.extend(
            [
                "## 对照差异",
                "",
                f"基线：`{comparison['baseline']}`；处理：`{comparison['treatment']}`。"
                f"成功配对种子：{comparison['paired_successful_seeds']}；"
                f"其中端点截断种子：{comparison['paired_censored_seeds']}。",
                "",
                "| 技能 | 指标 | 配对差值合计 | 正/零/负种子数 |",
                "| --- | --- | ---: | --- |",
            ]
        )
        for skill, metrics in comparison["skill_metrics"].items():
            for metric, item in metrics.items():
                lines.append(
                    f"| `{skill}` | `{metric}` | {_fmt(item['total_difference'])} | "
                    f"{item['positive_seeds']}/{item['zero_seeds']}/{item['negative_seeds']} |"
                )
        lines.extend(
            [
                "",
                "端点指标（capped 时被预算截断）：",
                "",
                "| 端点指标 | 平均配对差 | 配对数 |",
                "| --- | ---: | ---: |",
            ]
        )
        for metric, item in comparison["endpoint_metrics"].items():
            lines.append(f"| `{metric}` | {_fmt(item['mean_difference'])} | {item['pair_count']} |")
    lines.extend(["", "## 终局与限制", ""])
    for name, variant in variants.items():
        aggregate = variant["aggregate"]
        progress = aggregate["progress"]
        stop_reasons = (
            ", ".join(
                f"{reason}={count}" for reason, count in aggregate["capped_stop_reasons"].items()
            )
            or "无"
        )
        lines.append(
            f"- `{name}`：正常终局 {aggregate['terminal_runs']} 局，身份胜利 "
            f"{aggregate['identity_victory_runs']} 局，终局身份胜率 "
            f"{_fmt(aggregate['terminal_identity_victory_rate'])}；"
            f"capped {aggregate['capped_runs']} 局（停止原因：{stop_reasons}）"
            "不计作输赢；已分析对局平均执行 "
            f"{_fmt(progress['mean_phases_played'])} 阶段、"
            f"{_fmt(progress['mean_turns_started'])} 回合、"
            f"{_fmt(progress['mean_actions_taken'])} 行动。"
        )
    lines.append("")
    lines.extend(f"- {item}" for item in report["limitations"])
    lines.extend(["", "## 运行与重放", ""])
    reproduction = report.get("reproduction")
    if isinstance(reproduction, dict):
        full_command = reproduction.get("full_experiment_command") or reproduction.get(
            "experiment_command"
        )
        single_command = reproduction.get(
            "single_seed_anomaly_command_pattern"
        ) or reproduction.get("single_seed_command_pattern")
        if isinstance(full_command, str):
            lines.append(f"- 重新运行实验：`{full_command}`")
        if isinstance(single_command, str):
            lines.append(f"- 复现单个异常种子：`{single_command}`")
    for name, variant in variants.items():
        sources = variant["extension_sources"]
        lines.append(
            f"- `{name}` 扩展："
            + (", ".join(f"`{source}`" for source in sources) if sources else "无")
        )
        trace_paths = [
            run["trace_path"] for run in variant["runs"] if run["trace_path"] is not None
        ]
        if trace_paths:
            extension_args = " ".join(f"--extension {source}" for source in sources)
            lines.append(
                f"  重放示例：`uv run python -m sgs.simulation.development_cli replay "
                f"{trace_paths[0]} {extension_args}`"
            )
    lines.append("")
    return "\n".join(lines)


__all__ = [
    "EXPERIMENT_SCHEMA",
    "ExperimentSpec",
    "ExperimentVariant",
    "render_experiment_markdown",
    "run_development_experiment",
    "write_experiment_report",
]
