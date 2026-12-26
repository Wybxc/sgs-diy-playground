"""Launch reviewed reference runs. Check archived evidence independently of live admission."""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from collections.abc import Sequence
from hashlib import sha256
from pathlib import Path

from sgs.experiment.admission import ExperimentNotAdmitted
from sgs.rules.sdk import ContentError
from sgs.rules.sdk.loader import ExtensionLoadError
from sgs.simulation.development_cli import _load_trace_metrics
from sgs.simulation.production import DEFAULT_MAX_EFFECTS
from sgs.simulation.trace_report import analyze_traces, render_trace_report_markdown
from sgs.trace.replay import ReplayMismatch
from sgs.trace.serde import document_from_json

from .reference import ReferencePlan, read_reference, replay_reference, run_reference


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sgs-study", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser(
        "run", allow_abbrev=False, help="require a current release, draft and play eight seats"
    )
    run.add_argument("--seed", dest="seeds", action="append", type=int, required=True)
    run.add_argument("--draft-policy", choices=("first", "uniform"), default="uniform")
    run.add_argument("--draft-seed", type=int, default=1228299)
    run.add_argument("--max-phases", type=int, default=384)
    run.add_argument("--max-actions", type=int, default=1000)
    run.add_argument("--max-effects", type=int, default=DEFAULT_MAX_EFFECTS)
    run.add_argument("--output-dir", type=Path, required=True, help="new study directory")
    replay = commands.add_parser("replay", help="check a decision stream against the same release")
    replay.add_argument("path", type=Path)
    report = commands.add_parser("analyze", help="check the index and analyze saved traces only")
    report.add_argument("directory", type=Path)
    report.add_argument("--output-dir", type=Path, required=True, help="new report directory")
    report.add_argument(
        "--metric",
        type=Path,
        action="append",
        default=[],
        help="explicitly trusted analyst Python module, never loaded from the study",
    )
    return parser


def _write_report(directory: Path, output_dir: Path, metric_paths: Sequence[Path]) -> None:
    index_path = directory / "study.json"
    index_digest = sha256(index_path.read_bytes()).hexdigest()
    index, docs = read_reference(directory)
    if index_digest != sha256(index_path.read_bytes()).hexdigest():
        raise ValueError("study index changed during read")
    # The index hashes bind the files to one another. They cannot authenticate a file's author.
    report = analyze_traces(docs, extra_metrics=_load_trace_metrics(metric_paths))
    report["mode"] = "reference-archive"
    report["evidence_layers"]["admission"] = (
        "offline analysis checks archived files only. No current ruleset or policy admission."
    )
    report["archive"] = {
        "index_sha256": index_digest,
        "plan": index["plan"],
        "recorded_reference": index["reference"],
        "evidence": "checked saved bytes and linked records, no new admission decision",
    }
    markdown = render_trace_report_markdown(report)
    encoded = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    output_dir.mkdir(parents=True, exist_ok=False)
    (output_dir / "analysis.json").write_text(encoded + "\n", encoding="utf-8")
    (output_dir / "analysis.md").write_text(markdown, encoding="utf-8")
    print(f"核对 {len(docs)} 份轨迹及逐局索引，无需重演。报告位于 {output_dir}")


def _run(args: argparse.Namespace) -> int:
    plan = ReferencePlan(
        tuple(args.seeds),
        args.draft_policy,
        args.draft_seed,
        args.max_phases,
        args.max_actions,
        args.max_effects,
    )
    summary = run_reference(plan, args.output_dir)
    gate = summary["reference"]["rules_admission"]
    print(f"规则准入 {gate['covered']}/{gate['required']}，{gate['ruleset_version']}")
    print(
        f"八人参考池 {summary['status_counts']}，完整批次索引位于 {args.output_dir / 'study.json'}"
    )
    return 0 if all(r["status"] == "reference-terminal" for r in summary["runs"]) else 1


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "run":
            return _run(args)
        if args.command == "replay":
            raw = args.path.read_bytes()
            if args.path.suffix == ".gz":
                raw = gzip.decompress(raw)
            replayed = replay_reference(document_from_json(raw.decode()))
            print(f"重演一致，种子 {replayed.seed}，共 {len(replayed.records)} 条记录。")
        else:
            _write_report(args.directory, args.output_dir, args.metric)
    except (
        ExperimentNotAdmitted,
        ReplayMismatch,
        ContentError,
        ExtensionLoadError,
        OSError,
        ValueError,
        KeyError,
        TypeError,
        EOFError,
        IndexError,
        AttributeError,
    ) as error:
        print(f"sgs-study 操作失败，{error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
