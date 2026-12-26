"""Versioned policy comparison reports, telemetry, ablation, and replay."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from experiments.original_designs.cao_cao import MOU_CI
from sgs.contracts.choice import ChoiceView, Selection
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.rules.sdk.loader import ExtensionLoader
from sgs.simulation.policy_experiment import (
    PolicyExperimentSpec,
    PolicyVariant,
    render_policy_experiment_markdown,
    run_policy_experiment,
    write_policy_experiment_report,
)
from sgs.simulation.production import (
    structured_policy_factory,
    uniform_policy_factory,
)
from sgs.strategy.content import StrategyBundle, StrategyLoader, seat_policy_factory
from sgs.strategy.policies import BeliefStructuredPolicy, CognitiveStructuredPolicy
from sgs.strategy.threat import DEFAULT_PUBLIC_THREAT_MODEL
from tests.test_trace_report import ROSTER

ROOT = Path(__file__).resolve().parents[1]
CAO_SOURCE = ROOT / "experiments" / "original_designs" / "cao_cao.py"
CAO_STRATEGY_SOURCE = ROOT / "experiments" / "original_designs" / "cao_cao_strategy.py"
DONG_SOURCE = ROOT / "experiments" / "original_designs" / "dong_zhuo.py"
DONG_STRATEGY_SOURCE = ROOT / "experiments" / "original_designs" / "dong_zhuo_strategy.py"


class _InvalidPolicy:
    policy_id = "test-invalid"
    version = "1"

    async def decide(
        self, observation: Observation, request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        del observation, request, choice
        return Selection("none")


def test_policy_experiment_reports_versions_telemetry_failed_runs_ablation_and_replay(
    tmp_path: Path,
) -> None:
    content = ExtensionLoader().load_paths([CAO_SOURCE])
    bundle = StrategyLoader().load_paths([CAO_STRATEGY_SOURCE])
    ablated = StrategyBundle(
        packages=bundle.packages,
        contributions=(),
        recommendations=bundle.recommendations,
    )
    spec = PolicyExperimentSpec(
        experiment_id="policy-report-test",
        seeds=(1, 2),
        generals=("曹操",) * 8,
        roles=ROSTER,
        max_phases=8,
        max_actions=40,
        expected_skills={MOU_CI: "other"},
    )
    variants = (
        PolicyVariant("uniform", uniform_policy_factory, scenario_policy="uniform"),
        PolicyVariant("structured", structured_policy_factory),
        PolicyVariant(
            "cognitive",
            lambda _game_id, _player, _seed: CognitiveStructuredPolicy(bundle),
            strategy_manifest=bundle.manifest(),
        ),
        PolicyVariant(
            "ablated",
            lambda _game_id, _player, _seed: CognitiveStructuredPolicy(
                ablated,
                resource_model=None,
            ),
            strategy_bundle=ablated,
            strategy_manifest={"public_resource_model": None},
        ),
        PolicyVariant(
            "belief",
            lambda _game_id, _player, _seed: BeliefStructuredPolicy(bundle),
            strategy_manifest={
                **bundle.manifest(),
                "identity_model": "exact-joint-beliefs@1",
                "relationship_model": "standard-victory-side@1",
                "behavior_models": [
                    model.manifest() for model in BeliefStructuredPolicy().behavior_models
                ],
                "public_threat_model": DEFAULT_PUBLIC_THREAT_MODEL.manifest(),
            },
        ),
        PolicyVariant(
            "belief_no_behavior",
            lambda _game_id, _player, _seed: BeliefStructuredPolicy(
                bundle,
                behavior_models=(),
            ),
            strategy_manifest={
                **bundle.manifest(),
                "identity_model": "exact-joint-beliefs@1",
                "relationship_model": "standard-victory-side@1",
                "behavior_models": [],
                "public_threat_model": DEFAULT_PUBLIC_THREAT_MODEL.manifest(),
            },
        ),
        PolicyVariant(
            "belief_no_threat",
            lambda _game_id, _player, _seed: BeliefStructuredPolicy(
                bundle,
                threat_model=None,
            ),
            strategy_manifest={
                **bundle.manifest(),
                "identity_model": "exact-joint-beliefs@1",
                "relationship_model": "standard-victory-side@1",
                "behavior_models": [
                    model.manifest() for model in BeliefStructuredPolicy().behavior_models
                ],
                "public_threat_model": None,
            },
        ),
        PolicyVariant("invalid", lambda _game_id, _player, _seed: _InvalidPolicy()),
    )
    trace_dir = tmp_path / "traces"

    report = run_policy_experiment(
        spec,
        variants,
        content=content,
        trace_dir=trace_dir,
        baseline="structured",
        comparison_pairs=(
            ("ablated", "cognitive"),
            ("belief_no_threat", "belief"),
            ("belief_no_behavior", "belief"),
        ),
        replay_seed=1,
    )

    assert report["schema"] == "sgs.policy-experiment/1"
    assert report["mode"] == "development-not-admitted"
    assert report["admitted"] is False
    assert report["content"]["version"] == content.version
    assert report["variants"]["uniform"]["policy_versions_observed"] == ["uniform@1"]
    assert report["variants"]["structured"]["policy_versions_observed"] == [
        "structured-development@3"
    ]
    assert report["variants"]["cognitive"]["policy_versions_observed"][0].startswith(
        "cognitive-structured@10@"
    )
    assert report["variants"]["cognitive"]["strategy_manifest"]["contributions"]
    assert report["variants"]["ablated"]["strategy_manifest"]["contributions"] == []
    assert report["variants"]["ablated"]["strategy_manifest"]["fingerprint"] == (
        ablated.fingerprint
    )
    assert report["variants"]["ablated"]["strategy_manifest"]["public_resource_model"] is None
    assert (
        report["variants"]["cognitive"]["policy_versions_observed"]
        != report["variants"]["ablated"]["policy_versions_observed"]
    )
    assert report["variants"]["belief"]["policy_versions_observed"][0].startswith(
        "belief-structured@8+10@"
    )
    belief_version = report["variants"]["belief"]["policy_versions_observed"][0]
    no_threat_version = report["variants"]["belief_no_threat"]["policy_versions_observed"][0]
    assert "+threat:sgs.public-threat@2#" in belief_version
    assert "+threat:none+" in no_threat_version
    assert report["variants"]["belief"]["strategy_manifest"]["public_threat_model"]["model_id"] == (
        "sgs.public-threat"
    )
    assert (
        report["variants"]["belief_no_threat"]["strategy_manifest"]["public_threat_model"] is None
    )
    assert (
        report["variants"]["belief"]["policy_versions_observed"]
        != report["variants"]["belief_no_behavior"]["policy_versions_observed"]
    )
    assert (
        report["variants"]["belief"]["policy_versions_observed"]
        != report["variants"]["belief_no_threat"]["policy_versions_observed"]
    )
    cognitive = report["variants"]["cognitive"]
    ablated_report = report["variants"]["ablated"]
    assert cognitive["aggregate"]["policy_telemetry"]["instances_with_telemetry"] == 16
    assert cognitive["aggregate"]["policy_telemetry"]["total_decisions"] > 0
    assert cognitive["aggregate"]["policy_telemetry"]["source_counts"]
    assert ablated_report["aggregate"]["policy_telemetry"]["covered_decisions"] == 0
    assert ablated_report["aggregate"]["policy_telemetry"]["uncovered_rate"] == 1.0
    assert ablated_report["aggregate"]["policy_telemetry"]["unknown_selected_decisions"] == 0
    assert ablated_report["aggregate"]["policy_telemetry"]["unknown_action_kind_counts"] == {}
    ablated_telemetry = ablated_report["aggregate"]["policy_telemetry"]
    assert ablated_telemetry["fallback_counts"]["no_cognitive_contribution"] > 0
    assert (
        sum(ablated_telemetry["fallback_counts"].values()) == ablated_telemetry["total_decisions"]
    )
    belief_telemetry = report["variants"]["belief"]["aggregate"]["policy_telemetry"]
    assert belief_telemetry["covered_decisions"] > 0
    assert belief_telemetry["source_counts"]["identity-belief@1"] > 0
    assert belief_telemetry["source_counts"]["identity-relations@1"] > 0
    no_behavior = report["variants"]["belief_no_behavior"]["aggregate"]["policy_telemetry"]
    assert all(
        not source.startswith("identity-evidence:sgs.public-behavior.")
        for source in no_behavior["source_counts"]
    )
    for name in (
        "uniform",
        "structured",
        "cognitive",
        "ablated",
        "belief",
        "belief_no_behavior",
        "belief_no_threat",
    ):
        variant = report["variants"][name]
        assert variant["aggregate"]["failed_runs"] == 0
        assert variant["aggregate"]["legality"]["rejected_decisions"] == 0
        assert all(
            run["policy_telemetry"]["instances_with_telemetry"] >= 0 for run in variant["runs"]
        )
        assert variant["trace_analysis"]["win_rates"]["by_role"]
    for name in ("cognitive", "ablated", "belief", "belief_no_behavior", "belief_no_threat"):
        telemetry = report["variants"][name]["aggregate"]["policy_telemetry"]
        links = telemetry["trace_decision_links"]
        assert links["linked_decisions"] == telemetry["total_decisions"]
        assert links["missing_trace_records"] == 0
        assert links["trace_decisions_without_rationale"] == 0
        assert links["selection_mismatches"] == 0
        assert telemetry["rationale_groups"]
    cognitive_run = cognitive["runs"][0]
    run_telemetry = cognitive_run["policy_telemetry"]
    assert "decision_rationale_samples" not in run_telemetry
    rationales = cognitive["rationale_samples"]
    assert rationales
    scored_samples = [item for item in rationales if item.get("score_snapshot") is not None]
    assert scored_samples
    for sample in scored_samples:
        snapshot = sample["score_snapshot"]
        assert snapshot["compared_options"] >= 1
        assert isinstance(snapshot["selected_score"], int)
        if snapshot["compared_options"] > 1:
            assert snapshot["runner_up_score"] is not None
            assert snapshot["score_margin"] == abs(
                snapshot["selected_score"] - snapshot["runner_up_score"]
            )
    assert any(
        group.get("scored_decisions", 0) > 0 and group.get("mean_score_margin") is not None
        for group in cognitive["aggregate"]["policy_telemetry"]["rationale_groups"]
    )
    authored_samples = [
        item
        for item in rationales
        if any(source.startswith("diy.user_design.cao_cao") for source in item["sources"])
    ]
    assert authored_samples
    for sample in authored_samples:
        evidence = sample["cognition_evidence"]
        assert evidence
        assert all(
            item["query_kind"]
            and item["source"].endswith("@3")
            and item["skill_id"].startswith("diy.user_design.cao_cao")
            and isinstance(item["score"], (int, float))
            and isinstance(item["confidence"], (int, float))
            and isinstance(item["reason"], str)
            for item in evidence
        )
    gated_samples = [item for item in rationales if item.get("response_gate") is not None]
    assert gated_samples
    for sample in gated_samples:
        gate = sample["response_gate"]
        assert gate["mode"] in {"cognition_threshold", "resource_preference"}
        assert isinstance(gate["accepted"], bool)
        assert gate["sources"]
        if gate["mode"] == "resource_preference":
            assert gate["score"] is None and gate["threshold"] is None
        else:
            assert isinstance(gate["score"], (int, float))
            assert isinstance(gate["threshold"], (int, float))
    assert cognitive["rationale_samples_omitted"] == (
        cognitive["aggregate"]["policy_telemetry"]["total_decisions"] - len(rationales)
    )
    assert all(
        item["trace"] is not None
        and item["trace"]["matches_policy_selection"] is True
        and item["trace"]["accepted"] is True
        for item in rationales
    )
    assert all(
        item["trace"]["locator"]["decision_id"] == item["decision_id"]
        and item["trace"]["locator"]["game_id"] in {run["game_id"] for run in cognitive["runs"]}
        and item["trace"]["locator"]["seed"] in {run["seed"] for run in cognitive["runs"]}
        and item["trace"]["locator"]["seq"] > 0
        for item in rationales
    )
    assert {
        "game_id",
        "seed",
        "seq",
        "event_id",
        "decision_id",
        "invocation_id",
        "resolution_id",
        "rule_effect_id",
    } <= set(rationales[0]["trace"]["locator"])
    uniform_links = report["variants"]["uniform"]["runs"][0]["policy_telemetry"][
        "trace_decision_links"
    ]
    assert uniform_links["trace_decisions"] > 0
    assert uniform_links["telemetry_decisions"] == 0 and uniform_links["linked_decisions"] == 0
    invalid = report["variants"]["invalid"]
    assert invalid["aggregate"]["status_counts"] == {"invalid-policy": 2}
    assert invalid["aggregate"]["failed_runs"] == 2
    assert invalid["aggregate"]["legality"]["rejected_decisions"] > 0
    assert invalid["trace_analysis"]["win_rates"]["by_seat"] == {}
    assert "cognitive" in report["comparisons"]
    comparison = report["comparisons"]["cognitive"]
    assert comparison["paired_seeds"] == [1, 2]
    assert "status_changes" in comparison
    assert str(MOU_CI) in comparison["skill_metric_differences"]
    comparison_scalars = comparison["trace_metric_differences"]
    assert set(comparison_scalars) == {
        "resources",
        "targeting_and_responses",
        "decision_agency",
        "complexity",
        "cards_moved_by_source_skill",
        "cards_drawn_by_source_skill",
        "damage_by_source_skill",
        "healing_by_source_skill",
    }
    assert comparison_scalars["resources"]["card_moves_total"]["paired_differences"] == {
        "1": (
            next(run for run in report["variants"]["cognitive"]["runs"] if run["seed"] == 1)[
                "trace_scalars"
            ]["resources"]["card_moves_total"]
            - next(run for run in report["variants"]["structured"]["runs"] if run["seed"] == 1)[
                "trace_scalars"
            ]["resources"]["card_moves_total"]
        ),
        "2": (
            next(run for run in report["variants"]["cognitive"]["runs"] if run["seed"] == 2)[
                "trace_scalars"
            ]["resources"]["card_moves_total"]
            - next(run for run in report["variants"]["structured"]["runs"] if run["seed"] == 2)[
                "trace_scalars"
            ]["resources"]["card_moves_total"]
        ),
    }
    invalid_scalars = report["comparisons"]["invalid"]["trace_metric_differences"]
    assert invalid_scalars["resources"]["card_moves_total"]["observed_for_all_pairs"] is False
    assert invalid_scalars["resources"]["card_moves_total"]["total_difference"] is None
    assert (
        comparison_scalars["damage_by_source_skill"]["unattributed"]["observed_for_all_pairs"]
        is True
    )
    paired_comparisons = report["paired_comparisons"]
    assert [(item["baseline"], item["treatment"]) for item in paired_comparisons] == [
        ("ablated", "cognitive"),
        ("belief_no_threat", "belief"),
        ("belief_no_behavior", "belief"),
    ]
    threat_pair = paired_comparisons[1]
    expected_action_sum = sum(
        int(
            next(run for run in report["variants"]["belief"]["runs"] if run["seed"] == seed)[
                "outcome"
            ].get("actions_taken", 0)
        )
        - int(
            next(
                run for run in report["variants"]["belief_no_threat"]["runs"] if run["seed"] == seed
            )["outcome"].get("actions_taken", 0)
        )
        for seed in threat_pair["paired_successful_seeds"]
    )
    assert threat_pair["paired_seeds"] == [1, 2]
    assert threat_pair["progress_metric_differences"]["actions_taken"]["sum"] == expected_action_sum
    assert threat_pair["interpretation"].startswith("paired seed/id-budget comparison")
    with pytest.raises(ValueError, match="unknown comparison treatment"):
        run_policy_experiment(
            spec,
            variants,
            content=content,
            comparison_pairs=(("belief", "missing"),),
        )
    with pytest.raises(ValueError, match="two different variants"):
        run_policy_experiment(
            spec,
            variants,
            content=content,
            comparison_pairs=(("belief", "belief"),),
        )
    with pytest.raises(ValueError, match="duplicate comparison pair"):
        run_policy_experiment(
            spec,
            variants,
            content=content,
            comparison_pairs=(("belief", "cognitive"), ("belief", "cognitive")),
        )
    replay = report["replay_verification"]
    assert replay is not None and replay["seed"] == 1
    assert all(
        replay["variants"][name]["consistent"] is True
        for name in (
            "uniform",
            "structured",
            "cognitive",
            "ablated",
            "belief",
            "belief_no_behavior",
            "belief_no_threat",
        )
    )
    assert replay["variants"]["invalid"]["consistent"] is None
    assert replay["variants"]["invalid"]["skipped"] is True
    assert (trace_dir / "cognitive" / "1.trace.json").is_file()
    json_path = tmp_path / "report.json"
    markdown_path = tmp_path / "summary.md"
    write_policy_experiment_report(report, json_path=json_path, markdown_path=markdown_path)
    assert json.loads(json_path.read_text(encoding="utf-8")) == report
    markdown = markdown_path.read_text(encoding="utf-8")
    assert markdown == render_policy_experiment_markdown(report)
    assert "策略对照开发实验" in markdown
    assert "策略版本、合法性与覆盖率" in markdown
    assert "预算与截断诊断" in markdown
    assert "截断尾段以固定交互事件集合衡量" in markdown
    assert "身份与座次分层终局胜率（仅决胜终局；capped/平局/失败不计为输赢）" in markdown
    assert "边际胜率基线" in markdown
    win_rate_header = (
        "| 变体 | 分层 | 键 | 胜场 | 决胜终局样本 | 胜率 | 边际胜率 | Wilson 95% | capped 排除 |"
    )
    header_index = markdown.index(win_rate_header)
    assert markdown.index("- `cognitive` 的边际胜率基线") < header_index
    contiguous_table = []
    for line in markdown[header_index:].splitlines():
        if not line.startswith("|"):
            break
        contiguous_table.append(line)
    assert len(contiguous_table) > 2
    assert "| cognitive | seat | 1 |" in markdown
    assert "策略决策理由与证据定位" in markdown
    assert "有评分边际 / 平均边际" in markdown
    assert "策略评分" in markdown
    assert "策略评估：" in markdown
    assert "响应门槛：" in markdown
    assert "已关联 telemetry/轨迹决策" in markdown
    assert "定位样例" in markdown
    assert "指定消融配对汇总" in markdown
    assert "资源/行为配对差合计" in markdown
    assert "| `belief_no_threat` | `belief` |" in markdown
    assert "capped" in markdown
    assert "重放验证" in markdown
    assert json.loads(json.dumps(report, ensure_ascii=False)) == report


def test_policy_experiment_supports_mixed_roster_and_per_general_recommendations() -> None:
    content = ExtensionLoader().load_paths([CAO_SOURCE, DONG_SOURCE])
    bundle = StrategyLoader().load_paths([CAO_STRATEGY_SOURCE, DONG_STRATEGY_SOURCE])
    roster = ("曹操",) * 4 + ("董卓",) * 4
    general_ids_by_seat = {
        **{PlayerId(seat): content.general("曹操").id for seat in range(1, 5)},
        **{PlayerId(seat): content.general("董卓").id for seat in range(5, 9)},
    }
    spec = PolicyExperimentSpec(
        experiment_id="mixed-roster-policy",
        seeds=(1,),
        generals=roster,
        roles=ROSTER,
        max_phases=384,
        max_actions=1000,
    )
    variant = PolicyVariant(
        "recommended_mixed",
        seat_policy_factory(
            bundle,
            general_ids_by_seat=general_ids_by_seat,
            fallback=structured_policy_factory,
        ),
        description="mixed Cao Cao and Dong Zhuo roster with per-seat author recommendations",
        strategy_bundle=bundle,
    )

    report = run_policy_experiment(
        spec,
        (variant,),
        content=content,
        baseline=None,
        replay_seed=1,
    )

    assert report["config"]["generals"] == list(roster)
    observed = report["variants"]["recommended_mixed"]
    assert observed["aggregate"]["status_counts"] == {"development-terminal": 1}
    assert observed["aggregate"]["legality"]["rejected_decisions"] == 0
    [run] = observed["runs"]
    assert run["status"] == "development-terminal"
    for seat in range(1, 5):
        assert run["policy_versions"][str(seat)].startswith("diy.user-design.cao-cao.recommended@")
    for seat in range(5, 9):
        assert run["policy_versions"][str(seat)].startswith(
            "diy.user-design.dong-zhuo.recommended@"
        )
    assert all(
        f"+bundle:{bundle.fingerprint[:12]}" in version
        for version in run["policy_versions"].values()
    )
    assert set(observed["trace_analysis"]["win_rates"]["by_general"]) == {
        general_ids_by_seat[PlayerId(1)],
        general_ids_by_seat[PlayerId(5)],
    }
    assert set(observed["trace_analysis"]["win_rates"]["by_seat"]) == {
        str(seat) for seat in range(1, 9)
    }
    markdown = render_policy_experiment_markdown(report)
    assert f"| recommended_mixed | general | {general_ids_by_seat[PlayerId(1)]} |" in markdown
    assert f"| recommended_mixed | general | {general_ids_by_seat[PlayerId(5)]} |" in markdown
    assert (
        observed["trace_analysis"]["win_rates"]["marginal_baseline"]["pooled_seat_terminal_samples"]
        == 8
    )
    assert report["replay_verification"]["variants"]["recommended_mixed"]["consistent"] is True


def test_policy_experiment_rejects_duplicate_seeds() -> None:
    with pytest.raises(ValueError, match="seeds must be unique"):
        PolicyExperimentSpec(
            experiment_id="duplicate-seeds",
            seeds=(1, 1),
            generals=("曹操",) * 8,
        )
