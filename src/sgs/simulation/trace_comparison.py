"""Read-only paired comparisons over two groups of saved semantic traces.

The comparison never re-simulates games. It pairs traces by seed, excludes
pairs whose fixed scenario differs outside the intentionally variable content
and scenario-policy labels, and reports observed differences without turning
capped, failed or incompatible samples into wins or losses.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from sgs.contracts.trace import TraceDocument
from sgs.simulation.development_diagnostics import SkillMode, analyze_trace
from sgs.simulation.trace_report import analyze_traces, trace_scalar_metrics, trace_status

TRACE_COMPARISON_SCHEMA = "sgs.trace-comparison/1"
_SUCCESS_STATUSES = frozenset({"capped", "development-terminal"})
_VARIABLE_SCENARIO_FIELDS = frozenset({"content", "policy"})
_PROGRESS_METRICS = ("phases_played", "turns_started", "actions_taken")
_SKILL_METRICS = (
    "opportunities",
    "offer_decisions",
    "conversion_offer_decisions",
    "conversion_actions_offered",
    "virtual_card_commits",
    "committed",
    "completed",
    "failed",
    "rule_effects_applied",
    "rule_effects_revoked",
    "rule_effects_active_at_end",
)
_SUMMARY_SCALAR_GROUPS = (
    "resources",
    "targeting_and_responses",
    "decision_agency",
    "complexity",
)


def _by_seed(documents: Sequence[TraceDocument], label: str) -> dict[int, TraceDocument]:
    indexed: dict[int, TraceDocument] = {}
    for document in documents:
        if document.seed in indexed:
            ids = sorted((indexed[document.seed].game_id, document.game_id))
            raise ValueError(f"{label} traces contain duplicate seed {document.seed}: {ids!r}")
        indexed[document.seed] = document
    return indexed


def _scenario_differences(
    baseline: TraceDocument,
    treatment: TraceDocument,
) -> list[str]:
    baseline_profile = {
        key: value
        for key, value in baseline.scenario.items()
        if key not in _VARIABLE_SCENARIO_FIELDS
    }
    treatment_profile = {
        key: value
        for key, value in treatment.scenario.items()
        if key not in _VARIABLE_SCENARIO_FIELDS
    }
    missing = object()
    return [
        key
        for key in sorted(set(baseline_profile) | set(treatment_profile))
        if baseline_profile.get(key, missing) != treatment_profile.get(key, missing)
    ]


def _int_outcome(document: TraceDocument, key: str) -> int | None:
    outcome = document.outcome if isinstance(document.outcome, dict) else {}
    value = outcome.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _skill_value(
    diagnostics: Mapping[int, Any],
    seed: int,
    skill: str,
    metric: str,
) -> int | None:
    item = next(
        (skill_diag for skill_diag in diagnostics[seed].skills if skill_diag.skill == skill),
        None,
    )
    if item is None:
        return None
    value = getattr(item, metric, None)
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _paired_difference_report(
    values: Mapping[str, tuple[int | None, int | None]],
    successful_seeds: Sequence[int],
) -> dict[str, Any]:
    observed: dict[str, int] = {}
    missing: list[str] = []
    for seed in successful_seeds:
        baseline, treatment = values[str(seed)]
        if baseline is None or treatment is None:
            missing.append(str(seed))
            continue
        observed[str(seed)] = treatment - baseline
    if missing or not observed:
        return {
            "paired_differences": {},
            "total_difference": None,
            "positive_seeds": 0,
            "zero_seeds": 0,
            "negative_seeds": 0,
            "observed_for_all_pairs": False,
            "missing_seeds": sorted(missing),
        }
    return {
        "paired_differences": observed,
        "total_difference": sum(observed.values()),
        "positive_seeds": sum(value > 0 for value in observed.values()),
        "zero_seeds": sum(value == 0 for value in observed.values()),
        "negative_seeds": sum(value < 0 for value in observed.values()),
        "observed_for_all_pairs": True,
        "missing_seeds": [],
    }


def paired_scalar_metric_differences(
    baseline: Mapping[int, Mapping[str, Mapping[str, int]]],
    treatment: Mapping[int, Mapping[str, Mapping[str, int]]],
    successful_seeds: Sequence[int],
) -> dict[str, dict[str, dict[str, Any]]]:
    """Pair flat trace scalar metric groups by seed (treatment minus baseline)."""

    groups = sorted(
        {group for values in (*baseline.values(), *treatment.values()) for group in values}
    )
    result: dict[str, dict[str, dict[str, Any]]] = {}
    for group in groups:
        metrics = sorted(
            {
                metric
                for values in (*baseline.values(), *treatment.values())
                for metric in values.get(group, {})
            }
        )
        result[group] = {}
        for metric in metrics:
            values: dict[str, tuple[int | None, int | None]] = {}
            for seed in successful_seeds:
                raw_baseline = baseline.get(seed, {}).get(group, {}).get(metric)
                raw_treatment = treatment.get(seed, {}).get(group, {}).get(metric)
                values[str(seed)] = (
                    raw_baseline
                    if isinstance(raw_baseline, int) and not isinstance(raw_baseline, bool)
                    else None,
                    raw_treatment
                    if isinstance(raw_treatment, int) and not isinstance(raw_treatment, bool)
                    else None,
                )
            result[group][metric] = _paired_difference_report(values, successful_seeds)
    return result


def _terminal_outcome(document: TraceDocument) -> tuple[bool, dict[str, Any]]:
    outcome = document.outcome if isinstance(document.outcome, dict) else {}
    victory = outcome.get("victory")
    draw = outcome.get("draw")
    if isinstance(victory, dict):
        return True, {"victory": victory, "draw": None}
    if isinstance(draw, dict):
        return True, {"victory": None, "draw": draw}
    return False, {}


def compare_trace_groups(
    baseline_documents: Sequence[TraceDocument],
    treatment_documents: Sequence[TraceDocument],
    *,
    expected_skills: Mapping[str, SkillMode] | None = None,
) -> dict[str, Any]:
    """Compare two saved trace groups by seed without executing any game code."""

    baseline_docs = tuple(baseline_documents)
    treatment_docs = tuple(treatment_documents)
    if not baseline_docs:
        raise ValueError("trace comparison needs at least one baseline trace")
    if not treatment_docs:
        raise ValueError("trace comparison needs at least one treatment trace")
    expected = {str(skill): mode for skill, mode in (expected_skills or {}).items()}
    baseline_by_seed = _by_seed(baseline_docs, "baseline")
    treatment_by_seed = _by_seed(treatment_docs, "treatment")
    paired_seeds = sorted(set(baseline_by_seed) & set(treatment_by_seed))
    incompatible_pairs: dict[str, dict[str, Any]] = {}
    compatible_seeds: list[int] = []
    for seed in paired_seeds:
        differences = _scenario_differences(
            baseline_by_seed[seed],
            treatment_by_seed[seed],
        )
        if differences:
            incompatible_pairs[str(seed)] = {"fields": differences}
        else:
            compatible_seeds.append(seed)
    successful_seeds = [
        seed
        for seed in compatible_seeds
        if trace_status(baseline_by_seed[seed]) in _SUCCESS_STATUSES
        and trace_status(treatment_by_seed[seed]) in _SUCCESS_STATUSES
    ]
    status_changes = {
        str(seed): {
            "baseline": trace_status(baseline_by_seed[seed]),
            "treatment": trace_status(treatment_by_seed[seed]),
        }
        for seed in compatible_seeds
        if trace_status(baseline_by_seed[seed]) != trace_status(treatment_by_seed[seed])
    }

    progress: dict[str, Any] = {}
    for metric in _PROGRESS_METRICS:
        values = {
            str(seed): (
                _int_outcome(baseline_by_seed[seed], metric),
                _int_outcome(treatment_by_seed[seed], metric),
            )
            for seed in successful_seeds
        }
        progress[metric] = _paired_difference_report(values, successful_seeds)

    baseline_diagnostics = {
        document.seed: analyze_trace(document, expected_skills=expected or None)
        for document in baseline_docs
    }
    treatment_diagnostics = {
        document.seed: analyze_trace(document, expected_skills=expected or None)
        for document in treatment_docs
    }
    skill_names = sorted(
        {
            item.skill
            for seed in successful_seeds
            for item in (
                *baseline_diagnostics[seed].skills,
                *treatment_diagnostics[seed].skills,
            )
        }
        | set(expected)
    )
    skill_differences: dict[str, Any] = {}
    for skill in skill_names:
        skill_differences[skill] = {}
        for metric in _SKILL_METRICS:
            values = {
                str(seed): (
                    _skill_value(baseline_diagnostics, seed, skill, metric),
                    _skill_value(treatment_diagnostics, seed, skill, metric),
                )
                for seed in successful_seeds
            }
            skill_differences[skill][metric] = _paired_difference_report(
                values,
                successful_seeds,
            )

    terminal_seeds = [
        seed
        for seed in successful_seeds
        if trace_status(baseline_by_seed[seed]) == "development-terminal"
        and trace_status(treatment_by_seed[seed]) == "development-terminal"
    ]
    classified_terminal = 0
    same_outcome = 0
    same_victory = 0
    for seed in terminal_seeds:
        baseline_valid, baseline_outcome = _terminal_outcome(baseline_by_seed[seed])
        treatment_valid, treatment_outcome = _terminal_outcome(treatment_by_seed[seed])
        if not baseline_valid or not treatment_valid:
            continue
        classified_terminal += 1
        if baseline_outcome == treatment_outcome:
            same_outcome += 1
        if (
            isinstance(baseline_outcome["victory"], dict)
            and baseline_outcome["victory"] == treatment_outcome["victory"]
        ):
            same_victory += 1

    baseline_report = analyze_traces(baseline_docs, expected_skills=expected or None)
    treatment_report = analyze_traces(treatment_docs, expected_skills=expected or None)
    baseline_scalars = {
        seed: trace_scalar_metrics(baseline_by_seed[seed]) for seed in successful_seeds
    }
    treatment_scalars = {
        seed: trace_scalar_metrics(treatment_by_seed[seed]) for seed in successful_seeds
    }
    trace_metric_differences = paired_scalar_metric_differences(
        baseline_scalars,
        treatment_scalars,
        successful_seeds,
    )
    per_seed = [
        {
            "seed": seed,
            "baseline_game_id": baseline_by_seed[seed].game_id,
            "treatment_game_id": treatment_by_seed[seed].game_id,
            "compatible": seed in compatible_seeds,
            "baseline_status": trace_status(baseline_by_seed[seed]),
            "treatment_status": trace_status(treatment_by_seed[seed]),
        }
        for seed in paired_seeds
    ]
    return {
        "schema": TRACE_COMPARISON_SCHEMA,
        "mode": "development-not-admitted",
        "admitted": False,
        "pairing": {
            "key": "seed",
            "baseline_document_count": len(baseline_docs),
            "treatment_document_count": len(treatment_docs),
            "paired_seeds": paired_seeds,
            "compatible_seeds": compatible_seeds,
            "successful_seeds": successful_seeds,
            "unpaired_baseline_seeds": sorted(set(baseline_by_seed) - set(treatment_by_seed)),
            "unpaired_treatment_seeds": sorted(set(treatment_by_seed) - set(baseline_by_seed)),
            "incompatible_pairs": incompatible_pairs,
            "variable_scenario_fields_ignored": sorted(_VARIABLE_SCENARIO_FIELDS),
            "per_seed": per_seed,
        },
        "baseline": baseline_report,
        "treatment": treatment_report,
        "paired": {
            "status_changes": status_changes,
            "progress_metric_differences": progress,
            "skill_metric_differences": skill_differences,
            "trace_metric_differences": trace_metric_differences,
            "terminal_outcome_agreement": {
                "paired_terminal_runs": len(terminal_seeds),
                "classified_terminal_runs": classified_terminal,
                "unclassified_terminal_runs": len(terminal_seeds) - classified_terminal,
                "same_outcome_runs": same_outcome,
                "same_victory_runs": same_victory,
            },
            "interpretation": (
                "read-only paired seed differences within compatible fixed scenarios; "
                "capped/failed/incompatible pairs are not wins, losses or proof of formal strength"
            ),
        },
        "evidence_layers": {
            "trace_facts": (
                "per-group reports, statuses, progress fields and paired outcome comparisons"
            ),
            "descriptive_statistics": "paired differences over compatible successful seeds only",
            "policy_estimates": "not inferred by this read-only comparison",
            "hypotheses": "not emitted",
        },
        "limitations": [
            "read-only comparison does not re-simulate games or establish counterfactual causality",
            "content and scenario-policy labels may differ by design; all other scenario fields "
            "must match for pairing",
            "capped endpoints remain censored, failed runs are excluded from successful "
            "differences, and incompatible pairs are excluded",
            "resource and complexity differences count facts observed within each simulation "
            "horizon; capped pairs may contain fewer events and these differences are not "
            "terminal effects or causal estimates",
            "development-not-admitted output cannot establish formal strength or rules coverage",
        ],
    }


def render_trace_comparison_markdown(report: Mapping[str, Any]) -> str:
    """Render a compact human-readable paired report from the saved traces."""

    pairing = report["pairing"]
    lines = [
        "# Trace-first 只读配对比较报告",
        "",
        "> 仅比较两组已保存语义轨迹，不重新模拟。开发数据不构成正式准入、因果结论或强度结论。",
        "",
        "## 配对与兼容性",
        "",
        f"- 基线轨迹：{pairing['baseline_document_count']}；"
        f"处理轨迹：{pairing['treatment_document_count']}",
        f"- 共同 seed：{pairing['paired_seeds']}；兼容配对：{pairing['compatible_seeds']}；"
        f"双方成功/截断可配对：{pairing['successful_seeds']}",
        f"- 仅基线出现：{pairing['unpaired_baseline_seeds']}；"
        f"仅处理出现：{pairing['unpaired_treatment_seeds']}",
        f"- 配对时忽略的可变场景字段：{pairing['variable_scenario_fields_ignored']}；"
        "其余场景字段不一致的 pair 会被排除。",
    ]
    incompatible = pairing["incompatible_pairs"]
    if incompatible:
        lines.append(
            "- 不兼容配对："
            + "；".join(
                f"seed {seed}: {', '.join(details['fields'])}"
                for seed, details in incompatible.items()
            )
        )
    else:
        lines.append("- 不兼容配对：无")

    paired = report["paired"]
    lines.extend(["", "## 状态变化（仅兼容配对）", ""])
    changes = paired["status_changes"]
    if changes:
        lines.extend(["| Seed | 基线 | 处理 |", "| ---: | --- | --- |"])
        lines.extend(
            f"| {seed} | {data['baseline']} | {data['treatment']} |"
            for seed, data in changes.items()
        )
    else:
        lines.append("- 无兼容配对的状态变化。")

    lines.extend(
        [
            "",
            "## 进度差异（处理 - 基线；仅兼容且双方未失败的配对）",
            "",
            "| 指标 | 观测完整 | 合计差 | 正/零/负 seed 数 | 各 seed 差 |",
            "| --- | --- | ---: | --- | --- |",
        ]
    )
    for metric, data in paired["progress_metric_differences"].items():
        lines.append(
            f"| `{metric}` | {data['observed_for_all_pairs']} | "
            f"{'不可用' if data['total_difference'] is None else data['total_difference']} | "
            f"{data['positive_seeds']}/{data['zero_seeds']}/{data['negative_seeds']} | "
            f"{data['paired_differences'] or '不可用'} |"
        )

    lines.extend(
        [
            "",
            "## 资源、响应、决策与复杂度差异（处理 - 基线；仅兼容且双方未失败配对）",
            "",
            "| 分组 | 指标 | 观测完整 | 合计差 | 正/零/负 seed 数 | 各 seed 差 |",
            "| --- | --- | --- | ---: | --- | --- |",
        ]
    )
    for group, metrics in paired["trace_metric_differences"].items():
        if group not in _SUMMARY_SCALAR_GROUPS:
            continue
        for metric, data in metrics.items():
            lines.append(
                f"| `{group}` | `{metric}` | {data['observed_for_all_pairs']} | "
                f"{'不可用' if data['total_difference'] is None else data['total_difference']} | "
                f"{data['positive_seeds']}/{data['zero_seeds']}/{data['negative_seeds']} | "
                f"{data['paired_differences'] or '不可用'} |"
            )
    lines.append("- 按来源技能的牌移动、摸牌、伤害与治疗配对差保留在 JSON 明细。")

    agreement = paired["terminal_outcome_agreement"]
    lines.extend(
        [
            "",
            "## 终局结果一致性（双方正常终局配对）",
            "",
            f"- 正常终局配对：{agreement['paired_terminal_runs']}；"
            f"可分类终局：{agreement['classified_terminal_runs']}；"
            f"未分类终局：{agreement['unclassified_terminal_runs']}；"
            f"终局载荷一致：{agreement['same_outcome_runs']}；"
            f"胜利结果一致：{agreement['same_victory_runs']}。",
            "",
            "## 技能漏斗差异",
            "",
        ]
    )
    skill_diff = paired["skill_metric_differences"]
    if not skill_diff:
        lines.append("- 无技能观测。")
    else:
        lines.extend(
            [
                "| 技能 | 指标 | 观测完整 | 合计差 | 正/零/负 seed 数 |",
                "| --- | --- | --- | ---: | --- |",
            ]
        )
        for skill, metrics in skill_diff.items():
            for metric, data in metrics.items():
                lines.append(
                    f"| `{skill}` | `{metric}` | {data['observed_for_all_pairs']} | "
                    f"{'不可用' if data['total_difference'] is None else data['total_difference']}"
                    " | "
                    f"{data['positive_seeds']}/{data['zero_seeds']}/{data['negative_seeds']} |"
                )

    lines.extend(
        [
            "",
            "## 分组 Trace 摘要",
            "",
            "| 组 | 状态计数 | 规则版本 | 策略版本数 | 武将/实例胜率行 |",
            "| --- | --- | --- | ---: | ---: |",
        ]
    )
    for name in ("baseline", "treatment"):
        analysis = report[name]
        lines.append(
            f"| {name} | {analysis['dataset']['status_counts']} | "
            f"{analysis['dataset']['rules_versions']} | "
            f"{len(analysis['dataset']['policy_versions'])} | "
            f"{len(analysis['win_rates']['by_general'])} |"
        )
    lines.extend(["", "## 限制", ""])
    lines.extend(f"- {item}" for item in report["limitations"])
    lines.append("")
    return "\n".join(lines)


__all__ = [
    "TRACE_COMPARISON_SCHEMA",
    "compare_trace_groups",
    "paired_scalar_metric_differences",
    "render_trace_comparison_markdown",
]
