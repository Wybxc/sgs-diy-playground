"""Run the controlled development comparison for the original Lantern Warden.

Usage:
    uv run python experiments/run_lantern_experiment.py

The script writes machine-readable JSON, a readable Markdown report, and full
development traces. It is intentionally marked not admitted and is suitable
only for bounded development diagnosis, not formal strength claims.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from sgs.contracts.ids import PlayerId
from sgs.rules.identity import Role
from sgs.rules.sdk.loader import ExtensionLoader
from sgs.simulation.development_experiment import (
    ExperimentSpec,
    ExperimentVariant,
    run_development_experiment,
    write_experiment_report,
)

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIR = ROOT / "experiments" / "original_designs"
OUTPUT_DIR = ROOT / "experiments" / "results" / "lantern_comparison"
SKILL_ID = "diy.original.lantern_warden.lantern_covenant"
ROSTER: dict[PlayerId, Role] = {
    PlayerId(1): Role.LORD,
    PlayerId(2): Role.LOYALIST,
    PlayerId(3): Role.LOYALIST,
    PlayerId(4): Role.REBEL,
    PlayerId(5): Role.REBEL,
    PlayerId(6): Role.REBEL,
    PlayerId(7): Role.REBEL,
    PlayerId(8): Role.RENEGADE,
}


def build_report(
    *,
    seeds: tuple[int, ...],
    max_phases: int,
    max_actions: int,
    trace_dir: Path | None = None,
) -> dict[str, Any]:
    full_source = SOURCE_DIR / "lantern_warden_full.py"
    control_source = SOURCE_DIR / "lantern_warden_control.py"
    full_content = ExtensionLoader().load_paths([full_source])
    control_content = ExtensionLoader().load_paths([control_source])
    spec = ExperimentSpec(
        experiment_id="lantern-covenant-development",
        seeds=seeds,
        generals=("灯契师",) * 8,
        skill_modes={SKILL_ID: "active"},
        max_phases=max_phases,
        max_actions=max_actions,
        policy="structured",
        roles=ROSTER,
    )
    variants = (
        ExperimentVariant(
            name="full",
            content=full_content,
            extension_sources=(full_source.relative_to(ROOT).as_posix(),),
        ),
        ExperimentVariant(
            name="control",
            content=control_content,
            extension_sources=(control_source.relative_to(ROOT).as_posix(),),
        ),
    )
    report = run_development_experiment(
        spec,
        variants,
        trace_dir=(OUTPUT_DIR / "traces") if trace_dir is None else trace_dir,
        baseline="full",
        treatment="control",
    )
    for variant_report in report["variants"].values():
        for run in variant_report["runs"]:
            raw_trace_path = run["trace_path"]
            if raw_trace_path is not None:
                path = Path(raw_trace_path)
                try:
                    rendered = path.relative_to(ROOT).as_posix()
                except ValueError:
                    rendered = path.as_posix()
                run["trace_path"] = rendered
    report["reproduction"] = {
        "full_experiment_command": "uv run python experiments/run_lantern_experiment.py",
        "single_seed_anomaly_command_pattern": (
            "uv run python experiments/run_lantern_experiment.py "
            "--seeds <seed> --output-dir /tmp/lantern-check"
        ),
    }
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, nargs="+", default=list(range(1, 9)))
    parser.add_argument("--max-phases", type=int, default=384)
    parser.add_argument("--max-actions", type=int, default=2000)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    args = parser.parse_args()
    report = build_report(
        seeds=tuple(args.seeds),
        max_phases=args.max_phases,
        max_actions=args.max_actions,
        trace_dir=args.output_dir / "traces",
    )
    write_experiment_report(
        report,
        json_path=args.output_dir / "report.json",
        markdown_path=args.output_dir / "summary.md",
    )
    print(f"开发实验报告：{args.output_dir / 'summary.md'}")
    print(f"机器可读结果：{args.output_dir / 'report.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
