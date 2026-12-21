"""One-seat candidate-general substitution experiment keeps all other factors fixed."""

from __future__ import annotations

from pathlib import Path

from experiments.run_candidate_substitution_experiment import (
    BASELINE,
    TREATMENT,
    build_report,
)


def test_candidate_substitution_changes_only_focus_general_definition(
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
    blocks = report["config"]["blocks"]
    assert len(blocks) == 2
    for block in blocks:
        focus_index = int(block["focus_seat"]) - 1
        assert block["generals"][focus_index] == "曹操"
        assert all(
            general == "董卓"
            for index, general in enumerate(block["generals"])
            if index != focus_index
        )

    baseline = report["variants"][BASELINE]
    treatment = report["variants"][TREATMENT]
    assert baseline["content"]["version"] != treatment["content"]["version"]
    assert "sgs.fixture.standard-skills" in {
        package["name"] for package in baseline["content"]["packages"]
    }
    assert "diy.user-design.cao-cao" in {
        package["name"] for package in treatment["content"]["packages"]
    }
    assert "diy.user-design.dong-zhuo" in {
        package["name"] for package in baseline["content"]["packages"]
    }
    assert "diy.user-design.dong-zhuo" in {
        package["name"] for package in treatment["content"]["packages"]
    }

    for base_run, treat_run, block in zip(
        baseline["runs"],
        treatment["runs"],
        blocks,
        strict=True,
    ):
        assert base_run["block_id"] == treat_run["block_id"] == block["block_id"]
        assert base_run["legality"]["rejected_decisions"] == 0
        assert treat_run["legality"]["rejected_decisions"] == 0
        focus_seat = int(block["focus_seat"])
        assert base_run["general_ids"][focus_seat - 1] == "standard.cao_cao"
        assert treat_run["general_ids"][focus_seat - 1] == "diy.user_design.cao_cao"
        for seat in map(str, range(1, 9)):
            assert base_run["policy_versions"][seat] == treat_run["policy_versions"][seat]
            if int(seat) != focus_seat:
                assert (
                    base_run["general_ids"][int(seat) - 1]
                    == treat_run["general_ids"][int(seat) - 1]
                    == "diy.user_design.dong_zhuo"
                )
        assert Path(base_run["trace_path"]).is_file()
        assert Path(treat_run["trace_path"]).is_file()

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
    assert replay["block_id"] == blocks[0]["block_id"]
    assert all(item["consistent"] is True for item in replay["variants"].values())
    assert (
        report["reproduction"]["full_experiment_command"]
        == "uv run python -m experiments.run_candidate_substitution_experiment"
    )
