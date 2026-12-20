"""Two authored designs in one fixed-seed development strategy experiment."""

from __future__ import annotations

from pathlib import Path

from experiments.original_designs.dong_zhuo import BAO_XI, BENG_HUAI, JIAN_JI, RU_JING
from experiments.run_mixed_strategy_comparison import build_report


def test_mixed_original_design_experiment_composes_authored_strategies(tmp_path: Path) -> None:
    report = build_report(
        seeds=(1,),
        max_phases=384,
        max_actions=1000,
        trace_dir=tmp_path / "traces",
        replay_seed=1,
    )

    assert report["mode"] == "development-not-admitted"
    assert report["admitted"] is False
    assert report["config"]["generals"] == ["曹操"] * 4 + ["董卓"] * 4
    assert "snapshot-2026-12-19-complete.1#" in report["content"]["version"]
    assert report["replay_verification"]["seed"] == 1
    assert all(
        item["consistent"] and not item["skipped"]
        for item in report["replay_verification"]["variants"].values()
    )
    for name in (
        "uniform",
        "structured",
        "belief_with_cognition",
        "recommended_authors_without_cognition",
        "recommended_authors",
    ):
        variant = report["variants"][name]
        assert variant["aggregate"]["terminal_runs"] == 1
        assert variant["aggregate"]["failed_runs"] == 0
        assert variant["aggregate"]["legality"]["rejected_decisions"] == 0

    possible = "diy.user_design.cao_cao.mou_ci.cognition@2"
    jian_ji = "diy.user_design.dong_zhuo.jian_ji.cognition@2"
    cross_skill = "diy.user_design.dong_zhuo.cross_skill.cognition@1"
    generic = report["variants"]["belief_with_cognition"]["aggregate"]["policy_telemetry"]
    assert generic["source_counts"][possible] > 0
    skills = report["variants"]["recommended_authors"]["trace_analysis"]["skills"]
    assert skills[str(BAO_XI)]["funnel"]["committed"]["value"] > 0
    assert skills[str(BAO_XI)]["direct_effects"]["cards_moved_to_discard"] > 0
    assert skills[str(BAO_XI)]["direct_effects"]["max_health_gained"] > 0
    assert skills[str(RU_JING)]["funnel"]["opportunities"]["value"] >= 0
    assert skills[str(BENG_HUAI)]["funnel"]["committed"]["value"] >= 0
    assert skills[str(JIAN_JI)]["funnel"]["committed"]["value"] >= 0
    assert (
        skills[str(JIAN_JI)]["direct_effects"]["cards_drawn"]
        == skills[str(JIAN_JI)]["funnel"]["committed"]["value"]
    )

    recommended = report["variants"]["recommended_authors"]
    versions = recommended["policy_versions_observed"]
    assert any(version.startswith("diy.user-design.cao-cao.recommended@") for version in versions)
    assert any(version.startswith("diy.user-design.dong-zhuo.recommended@") for version in versions)
    assert recommended["aggregate"]["policy_telemetry"]["source_counts"][possible] > 0
    assert (
        report["reproduction"]["full_experiment_command"]
        == "uv run python -m experiments.run_mixed_strategy_comparison"
    )

    ablated = report["variants"]["recommended_authors_without_cognition"]
    assert ablated["policy_versions_observed"] != versions
    assert ablated["aggregate"]["policy_telemetry"]["source_counts"].get(possible, 0) == 0
    assert ablated["aggregate"]["policy_telemetry"]["source_counts"].get(jian_ji, 0) == 0
    assert ablated["aggregate"]["policy_telemetry"]["source_counts"].get(cross_skill, 0) == 0
    assert any(
        pair["baseline"] == "recommended_authors_without_cognition"
        and pair["treatment"] == "recommended_authors"
        for pair in report["paired_comparisons"]
    )
