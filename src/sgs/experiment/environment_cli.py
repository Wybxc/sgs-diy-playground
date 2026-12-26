"""Lock, execute and inspect eight-seat development environments."""

from __future__ import annotations

import argparse
import sys
import zlib
from collections.abc import Sequence
from hashlib import sha256
from pathlib import Path

from sgs.experiment.environment import Environment
from sgs.experiment.environment_archive import (
    INDEX,
    EnvironmentArchive,
    run_batch,
    trace_bytes,
    write_json,
)
from sgs.experiment.packs import PackCatalog, read_table
from sgs.replay.report import export_evidence
from sgs.rules.sdk import ContentError
from sgs.rules.sdk.loader import ExtensionLoadError
from sgs.simulation.development_cli import _load_trace_metrics
from sgs.simulation.trace_report import analyze_traces, render_trace_report_markdown
from sgs.strategy.content import StrategyContentError, StrategyLoadError
from sgs.trace.replay import ReplayMismatch
from sgs.trace.serde import document_from_json


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sgs-env", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    lock = commands.add_parser("lock", help="resolve trusted local code and pin a plan")
    run = commands.add_parser("run", help="require the locked environment and play every seed")
    replay = commands.add_parser("replay", help="consume the saved chance and decision streams")
    analyze = commands.add_parser("analyze", help="check saved files only, without loading packs")
    for sub in (lock, run, replay):
        sub.add_argument("catalog", type=Path, help="trusted local package catalog")
    lock.add_argument("plan", type=Path, help="environment TOML or JSON")
    lock.add_argument("-o", "--output", type=Path, required=True, help="new JSON lock file")
    for sub in (run, replay):
        sub.add_argument("lock", type=Path)
    replay.add_argument("trace", type=Path, help="trace JSON or JSON.GZ")
    run.add_argument("--verify-replay", action="store_true", help="replay each nonfailed run")
    analyze.add_argument("directory", type=Path, help="existing batch directory")
    for sub in (run, analyze):
        sub.add_argument("--output-dir", type=Path, required=True, help="new output directory")
    analyze.add_argument(
        "--metric",
        type=Path,
        action="append",
        default=[],
        help="trusted local analyst module, never loaded from the batch",
    )
    analyze.add_argument(
        "--replay",
        type=int,
        action="append",
        default=[],
        metavar="SEED",
        help="include offline analyst HTML for this seed with report links (repeatable)",
    )
    return parser


def analyze_batch(
    directory: Path, output: Path, metrics: Sequence[Path] = (), replays: Sequence[int] = ()
) -> None:
    archive = EnvironmentArchive.open(directory)
    if set(replays) - set(archive.plan.seeds):
        raise ValueError("requested replay seed outside this batch")
    docs = tuple(archive.documents())
    report = analyze_traces(docs, extra_metrics=_load_trace_metrics(metrics))
    report["environment"] = {
        "index_sha256": archive.index_sha256,
        "lock_digest": archive.index["lock"]["digest"],
        "design": archive.plan.design,
        "evidence": "checked archived files only, no new replays or admission",
    }
    markdown = render_trace_report_markdown(report)
    markdown += (
        f"\n## 武将池与分配\n\n实验类型为 `{archive.plan.design}`。"
        f"环境摘要为 `{archive.index['lock']['digest']}`。"
        f"逐局索引摘要为 `{archive.index_sha256}`。"
        "实际策略见逐席版本。索引中的重演标志为运行时记录，本次分析只核对归档。\n"
    )
    output.mkdir(parents=True, exist_ok=False)
    report_file = output / "analysis.json"
    write_json(report_file, report)
    if replays:
        export_evidence(docs, set(replays), directory / INDEX, report_file, output)
        markdown += "\n[从指标定位到所选对局](evidence.html)。全知离线视角，含隐藏信息。\n"
    if sha256((directory / INDEX).read_bytes()).hexdigest() != archive.index_sha256:
        raise ValueError("batch index changed during analysis")
    (output / "analysis.md").write_text(markdown, encoding="utf-8")
    print(f"已核对 {len(docs)} 局，开发分析报告位于 {output}")


def _execute(args: argparse.Namespace) -> int:
    if args.command == "analyze":
        analyze_batch(args.directory, args.output_dir, args.metric, args.replay)
        return 0
    catalog = PackCatalog.read(args.catalog)
    if args.command == "lock":
        if args.output.suffix.lower() != ".json":
            raise ValueError("use a .json file for the environment lock")
        env = Environment.resolve(catalog, read_table(args.plan))
        write_json(args.output, env.lock())
        print(f"{env.plan.design} · {len(env.plan.seeds)} 局 · {env.fingerprint}")
        return 0
    lock = read_table(args.lock)
    if args.command == "replay":
        env = Environment.from_lock(catalog, lock)
        doc = document_from_json(trace_bytes(args.trace).decode())
        if env.replay(doc) != doc:
            raise ReplayMismatch("replayed document differs")
        print(f"重演一致，种子 {doc.seed}，共 {len(doc.records)} 条记录。")
        return 0
    summary = run_batch(catalog, lock, args.output_dir, verify_replay=args.verify_replay)
    print(f"开发对局 {summary['status_counts']}，索引位于 {args.output_dir / INDEX}")
    return 0 if set(summary["status_counts"]) == {"development-terminal"} else 1


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return _execute(args)
    except (
        ContentError,
        ExtensionLoadError,
        StrategyContentError,
        StrategyLoadError,
        ReplayMismatch,
        OSError,
        EOFError,
        ValueError,
        KeyError,
        IndexError,
        AttributeError,
        TypeError,
        zlib.error,
    ) as exc:
        print(f"sgs-env 操作失败，{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
