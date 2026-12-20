"""Fixed-seed strategy report exposes the pressure-floor ablation."""

from __future__ import annotations

from pathlib import Path

from experiments.run_strategy_comparison import build_report


def test_strategy_comparison_experiment_exposes_independent_pressure_floor_ablation(
    tmp_path: Path,
) -> None:
    report = build_report(
        seeds=(1,),
        max_phases=24,
        max_actions=120,
        trace_dir=tmp_path / "traces",
        replay_seed=1,
    )

    assert report["mode"] == "development-not-admitted"
    assert report["admitted"] is False
    full = report["variants"]["belief_with_cognition"]
    ablated = report["variants"]["belief_no_pressure_floor"]
    assert full["strategy_manifest"]["public_threat_model"]["pressure_floor_weight"] == 0.8
    assert ablated["strategy_manifest"]["public_threat_model"]["pressure_floor_weight"] == 0.0
    assert full["policy_versions_observed"] != ablated["policy_versions_observed"]
    pair = next(
        item
        for item in report["paired_comparisons"]
        if (
            item["baseline"],
            item["treatment"],
        )
        == ("belief_no_pressure_floor", "belief_with_cognition")
    )
    assert pair["paired_seeds"] == [1]
    assert (
        pair["trace_metric_differences"]["resources"]["card_moves_total"]["observed_for_all_pairs"]
        is True
    )
    assert full["aggregate"]["legality"]["rejected_decisions"] == 0
    assert ablated["aggregate"]["legality"]["rejected_decisions"] == 0
