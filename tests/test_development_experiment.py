"""Controlled original-general experiment reports, paired deltas, and trace replay."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sgs.contracts.ids import PlayerId
from sgs.rules.identity import Role
from sgs.rules.sdk import source_digest
from sgs.rules.sdk.loader import ExtensionLoader
from sgs.simulation.development_experiment import (
    ExperimentSpec,
    ExperimentVariant,
    render_experiment_markdown,
    run_development_experiment,
    write_experiment_report,
)
from sgs.simulation.production import DevelopmentConfig, run_development_game
from sgs.trace.serde import document_from_json

ROOT = Path(__file__).resolve().parents[1]
SKILL_ID = "diy.original.lantern_warden.lantern_covenant"
ROSTER = {
    PlayerId(1): Role.LORD,
    PlayerId(2): Role.LOYALIST,
    PlayerId(3): Role.LOYALIST,
    PlayerId(4): Role.REBEL,
    PlayerId(5): Role.REBEL,
    PlayerId(6): Role.REBEL,
    PlayerId(7): Role.REBEL,
    PlayerId(8): Role.RENEGADE,
}


def _variants() -> tuple[ExperimentVariant, ExperimentVariant]:
    full_path = ROOT / "tests" / "fixtures" / "diy" / "lantern_warden_full.py"
    control_path = ROOT / "tests" / "fixtures" / "diy" / "lantern_warden_control.py"
    return (
        ExperimentVariant(
            "full",
            ExtensionLoader().load_paths([full_path]),
            (full_path.relative_to(ROOT).as_posix(),),
        ),
        ExperimentVariant(
            "control",
            ExtensionLoader().load_paths([control_path]),
            (control_path.relative_to(ROOT).as_posix(),),
        ),
    )


def test_controlled_experiment_reports_paired_direct_effects_and_replayable_traces(
    tmp_path: Path,
) -> None:
    full, control = _variants()
    spec = ExperimentSpec(
        experiment_id="lantern-test",
        seeds=(1, 2),
        generals=("灯契师",) * 8,
        skill_modes={SKILL_ID: "active"},
        max_phases=192,
        max_actions=600,
        policy="structured",
        roles=ROSTER,
    )
    trace_dir = tmp_path / "traces"

    report = run_development_experiment(
        spec,
        (full, control),
        trace_dir=trace_dir,
        baseline="full",
        treatment="control",
    )

    assert report["schema"] == "sgs.development-experiment/1"
    assert report["mode"] == "development-not-admitted"
    assert report["admitted"] is False
    assert report["variants"]["full"]["aggregate"]["status_counts"] == {"capped": 2}
    assert report["variants"]["control"]["aggregate"]["status_counts"] == {"capped": 2}
    full_skill = report["variants"]["full"]["aggregate"]["skills"][SKILL_ID]
    control_skill = report["variants"]["control"]["aggregate"]["skills"][SKILL_ID]
    assert full_skill["health_recovered"] > 0
    assert full_skill["heal_events"] == full_skill["health_recovered"]
    assert control_skill["health_recovered"] == 0
    assert control_skill["heal_events"] == 0
    comparison = report["comparison"]
    assert comparison["baseline"] == "full" and comparison["treatment"] == "control"
    assert comparison["paired_successful_seeds"] == [1, 2]
    assert comparison["paired_censored_seeds"] == [1, 2]
    heal_delta = comparison["skill_metrics"][SKILL_ID]["health_recovered"]
    assert heal_delta["total_difference"] < 0
    assert heal_delta["negative_seeds"] == 2
    assert heal_delta["positive_seeds"] == 0
    assert comparison["endpoint_metrics"]["owner_final_mean_health"][
        "endpoint_censored_when_capped"
    ]

    for variant_name, variant in (("full", full), ("control", control)):
        for seed in (1, 2):
            trace_path = trace_dir / variant_name / f"{seed}.trace.json"
            assert trace_path.is_file()
            document = document_from_json(trace_path.read_text(encoding="utf-8"))
            config = DevelopmentConfig.from_document(document)
            replayed = run_development_game(config, content=variant.content, replay=document)
            assert replayed.trace == document

    json_path = tmp_path / "report.json"
    markdown_path = tmp_path / "summary.md"
    write_experiment_report(report, json_path=json_path, markdown_path=markdown_path)
    assert json.loads(json_path.read_text(encoding="utf-8")) == report
    markdown = markdown_path.read_text(encoding="utf-8")
    assert markdown == render_experiment_markdown(report)
    assert "未通过正式规则覆盖门禁" in markdown
    assert "配对差值合计" in markdown
    assert "治疗次数" in markdown


def test_checked_in_lantern_report_matches_original_sources_and_discloses_limits() -> None:
    result_dir = ROOT / "tests" / "fixtures" / "results" / "lantern_comparison"
    report = json.loads((result_dir / "report.json").read_text(encoding="utf-8"))
    summary = (result_dir / "summary.md").read_text(encoding="utf-8")

    assert report["admitted"] is False
    assert report["mode"] == "development-not-admitted"
    assert report["config"]["seeds"] == list(range(1, 9))
    for variant, filename in (
        ("full", "lantern_warden_full.py"),
        ("control", "lantern_warden_control.py"),
    ):
        source = ROOT / "tests" / "fixtures" / "diy" / filename
        pin = report["variants"][variant]["content"]["packages"][0]
        assert pin["digest"] == source_digest(source)
        assert f"#{pin['digest']}" in report["variants"][variant]["content"]["version"]
    full_skill = report["variants"]["full"]["aggregate"]["skills"][SKILL_ID]
    control_skill = report["variants"]["control"]["aggregate"]["skills"][SKILL_ID]
    assert full_skill["health_recovered"] > 0
    assert control_skill["health_recovered"] == 0
    assert report["variants"]["full"]["aggregate"]["status_counts"] == {"capped": 8}
    assert report["variants"]["control"]["aggregate"]["status_counts"] == {
        "capped": 5,
        "development-terminal": 3,
    }
    assert report["variants"]["full"]["aggregate"]["failed_runs"] == 0
    assert report["variants"]["control"]["aggregate"]["failed_runs"] == 0
    assert (
        report["comparison"]["skill_metrics"][SKILL_ID]["health_recovered"]["total_difference"] < 0
    )
    assert report["comparison"]["paired_successful_seeds"] == list(range(1, 9))
    assert report["comparison"]["paired_censored_seeds"] == list(range(1, 9))
    assert report["comparison"]["endpoint_metrics"]["owner_final_mean_health"][
        "endpoint_censored_when_capped"
    ]
    assert "未通过正式规则覆盖门禁" in summary
    assert "capped" in summary
    assert "### 失败运行" not in summary
    assert "端点截断" in summary


def test_development_experiment_rejects_duplicate_seeds() -> None:
    with pytest.raises(ValueError, match="seeds must be unique"):
        ExperimentSpec(
            experiment_id="duplicate-seeds",
            seeds=(1, 1),
            generals=("灯契师",) * 8,
            skill_modes={SKILL_ID: "active"},
        )
