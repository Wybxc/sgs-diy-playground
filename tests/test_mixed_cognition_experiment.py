"""Real blocked mixed-roster experiment exercises the predeclared factor workflow."""

from __future__ import annotations

from pathlib import Path

from experiments.run_mixed_cognition_experiment import build_report


def test_mixed_roster_cognition_experiment_changes_only_other_seat_cognition(
    tmp_path: Path,
) -> None:
    report = build_report(
        seeds=(1, 2),
        max_phases=384,
        max_actions=1000,
        trace_dir=tmp_path / "traces",
        replay_seed=1,
    )

    assert report["mode"] == "development-not-admitted"
    assert report["admitted"] is False
    assert report["design"]["kind"] == "paired_scenario_blocks"
    assert report["status_totals"] == {"development-terminal": 4}
    assert all(
        variant["aggregate"]["legality"]["rejected_decisions"] == 0
        for variant in report["variants"].values()
    )
    control = report["variants"]["other_seats_without_authored_cognition"]
    treatment = report["variants"]["other_seats_full_authored_cognition"]
    assert control["strategy_manifest"]["composition"] == "per_seat_block"
    assert control["strategy_manifest"]["other_seats_environment"]["contributions"] == []
    assert treatment["strategy_manifest"]["other_seats_environment"]["contributions"]
    blocks_by_id = {block["block_id"]: block for block in report["config"]["blocks"]}
    for control_run, treatment_run in zip(control["runs"], treatment["runs"], strict=True):
        assert control_run["block_id"] == treatment_run["block_id"]
        assert control_run["legality"]["rejected_decisions"] == 0
        assert treatment_run["legality"]["rejected_decisions"] == 0
        focus_seat = str(blocks_by_id[control_run["block_id"]]["focus_seat"])
        assert (
            control_run["policy_versions"][focus_seat]
            == treatment_run["policy_versions"][focus_seat]
        )
        for seat in map(str, range(1, 9)):
            if seat != focus_seat:
                assert (
                    control_run["policy_versions"][seat] != treatment_run["policy_versions"][seat]
                )
        assert Path(control_run["trace_path"]).is_file()
        assert Path(treatment_run["trace_path"]).is_file()
    [comparison] = report["paired_comparisons"]
    primary = comparison["block_primary_analysis"]
    assert primary["pairing_key"] == "block_id+seed"
    assert primary["planned_blocks"] == 2
    assert primary["complete_primary_pairs"] == 2
    assert primary["bootstrap"]["resamples"] == 2000
    assert len(primary["blocks"]) == 2
    assert all(row["baseline"]["trace_path"] for row in primary["blocks"])
    replay = report["replay_verification"]
    assert replay is not None
    assert replay["block_id"] == report["config"]["blocks"][0]["block_id"]
    assert all(item["consistent"] is True for item in replay["variants"].values())
