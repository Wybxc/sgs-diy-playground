"""Development ablation for the user-authored Cao Cao design 〖谋刺〗.

Usage:
    uv run python experiments/run_cao_cao_experiment.py

Outputs are explicitly development-not-admitted and are not formal strength
or rule-coverage claims.
"""

from __future__ import annotations

import argparse
import contextlib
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
from sgs.simulation.production import DEFAULT_MAX_EFFECTS

ROOT = Path(__file__).resolve().parents[1]
DESIGN_DIR = ROOT / "experiments" / "original_designs"
CONTROL_DIR = ROOT / "experiments" / "controls"
OUTPUT_DIR = ROOT / "experiments" / "results" / "cao_cao_comparison"
SKILL_ID = "diy.user_design.cao_cao.mou_ci"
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
    max_effects: int = DEFAULT_MAX_EFFECTS,
    trace_dir: Path | None = None,
) -> dict[str, Any]:
    full_source = DESIGN_DIR / "cao_cao.py"
    control_source = CONTROL_DIR / "cao_cao_ablation.py"
    spec = ExperimentSpec(
        experiment_id="cao-cao-mou-ci-development",
        seeds=seeds,
        generals=("曹操",) * 8,
        skill_modes={SKILL_ID: "other"},
        max_phases=max_phases,
        max_actions=max_actions,
        max_effects=max_effects,
        policy="structured",
        roles=ROSTER,
    )
    variants = (
        ExperimentVariant(
            "design",
            ExtensionLoader().load_paths([full_source]),
            (full_source.relative_to(ROOT).as_posix(),),
        ),
        ExperimentVariant(
            "ablation",
            ExtensionLoader().load_paths([control_source]),
            (control_source.relative_to(ROOT).as_posix(),),
        ),
    )
    report = run_development_experiment(
        spec,
        variants,
        trace_dir=(OUTPUT_DIR / "traces") if trace_dir is None else trace_dir,
        baseline="design",
        treatment="ablation",
    )
    for variant in report["variants"].values():
        for run in variant["runs"]:
            raw_path = run.get("trace_path")
            if isinstance(raw_path, str):
                with contextlib.suppress(ValueError):
                    run["trace_path"] = (
                        Path(raw_path).resolve().relative_to(ROOT.resolve()).as_posix()
                    )
    report["reproduction"] = {
        "full_experiment_command": "uv run python experiments/run_cao_cao_experiment.py",
        "single_seed_anomaly_command_pattern": (
            "uv run python experiments/run_cao_cao_experiment.py "
            "--seeds <seed> --output-dir /tmp/cao-cao-check"
        ),
        "design_source": full_source.relative_to(ROOT).as_posix(),
        "ablation_source": control_source.relative_to(ROOT).as_posix(),
        "design_status": "complete.1 user-design development snapshot; not formal coverage",
    }
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, nargs="+", default=list(range(1, 9)))
    parser.add_argument("--max-phases", type=int, default=192)
    parser.add_argument("--max-actions", type=int, default=600)
    parser.add_argument("--max-effects", type=int, default=DEFAULT_MAX_EFFECTS)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    args = parser.parse_args()
    report = build_report(
        seeds=tuple(args.seeds),
        max_phases=args.max_phases,
        max_actions=args.max_actions,
        max_effects=args.max_effects,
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
