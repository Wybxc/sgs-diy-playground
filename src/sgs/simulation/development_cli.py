"""CLI for bounded, non-admitted production-rule development simulations.

The command composes the existing production runner, extension loader, trace
serializer and replay verification. It produces development traces and status
counts only; capped or failed runs are never presented as formal experimental
results or ordinary victories.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from sgs.rules.sdk import ContentBundle, ContentError
from sgs.rules.sdk.loader import ExtensionLoader, ExtensionLoadError
from sgs.trace.replay import ReplayMismatch
from sgs.trace.serde import document_from_json, document_to_json

from .production import DevelopmentConfig, run_development_batch, run_development_game

SUMMARY_SCHEMA = "sgs.development-batch/1"
_SUCCESS_STATUSES = frozenset({"development-terminal", "capped"})


def _safe_name(value: str) -> str:
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("._")
    return name or "development-run"


def _load_content(paths: Sequence[Path]) -> ContentBundle | None:
    if not paths:
        return None
    loader = ExtensionLoader()
    return loader.load_paths(paths)


def _content_summary(content: ContentBundle | None) -> dict[str, Any]:
    if content is None:
        return {"version": None, "packages": []}
    return {
        "version": content.version,
        "packages": [
            {
                "name": pin.name,
                "version": pin.version,
                "digest": pin.digest,
            }
            for pin in content.packages
        ],
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sgs-dev",
        description=(
            "Run or replay bounded production-rule development simulations. "
            "Outputs are not admitted formal experiments or strength evidence."
        ),
    )
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run", help="run one or more reproducible development seeds")
    run.add_argument("--seed", dest="seeds", type=int, action="append")
    run.add_argument("--game-id", default="standard-military-development")
    run.add_argument("--max-phases", type=int, default=200)
    run.add_argument("--max-actions", type=int, default=500)
    run.add_argument("--policy", choices=("uniform", "structured"), default="structured")
    run.add_argument(
        "--general",
        dest="generals",
        action="append",
        help="assign one general to each of the eight seats (repeat exactly eight times)",
    )
    run.add_argument(
        "--extension",
        dest="extensions",
        type=Path,
        action="append",
        default=[],
        help="trusted Python extension package/file to load before resolving content",
    )
    run.add_argument("--trace-dir", type=Path, help="write each complete trace JSON here")
    run.add_argument("--summary", type=Path, help="write the batch status summary JSON here")
    run.add_argument("--json", action="store_true", help="print the batch summary as JSON")

    replay = commands.add_parser("replay", help="re-execute one trace from its initial setup")
    replay.add_argument("trace", type=Path)
    replay.add_argument(
        "--extension",
        dest="extensions",
        type=Path,
        action="append",
        default=[],
        help="trusted extension used to resolve assigned generals",
    )
    replay.add_argument("--json", action="store_true", help="print the replay result as JSON")
    return parser


def _run_command(args: argparse.Namespace) -> int:
    seeds = [7] if args.seeds is None else args.seeds
    try:
        content = _load_content(args.extensions)
        generals = None if args.generals is None else tuple(args.generals)
        configs = tuple(
            DevelopmentConfig(
                seed=seed,
                game_id=f"{args.game_id}-{seed}",
                max_phases=args.max_phases,
                max_actions=args.max_actions,
                policy=args.policy,
                generals=generals,
            )
            for seed in seeds
        )
        runs = run_development_batch(configs, content=content)
        trace_paths: list[str | None] = []
        if args.trace_dir is not None:
            args.trace_dir.mkdir(parents=True, exist_ok=True)
            for item in runs:
                path = args.trace_dir / f"{_safe_name(item.trace.game_id)}.trace.json"
                path.write_text(document_to_json(item.trace, indent=2), encoding="utf-8")
                trace_paths.append(str(path))
        else:
            trace_paths = [None] * len(runs)
        run_summaries = [
            {
                "game_id": item.trace.game_id,
                "seed": item.trace.seed,
                "status": item.status,
                "error": item.error,
                "records": len(item.trace.records),
                "decisions": len(item.trace.decisions),
                "outcome": item.trace.outcome,
                "trace_path": trace_path,
            }
            for item, trace_path in zip(runs, trace_paths, strict=True)
        ]
        counts = Counter(item.status for item in runs)
        summary = {
            "schema": SUMMARY_SCHEMA,
            "mode": "development-not-admitted",
            "content": _content_summary(content),
            "config": {
                "policy": args.policy,
                "max_phases": args.max_phases,
                "max_actions": args.max_actions,
                "generals": None if args.generals is None else list(args.generals),
                "seeds": seeds,
            },
            "counts": dict(sorted(counts.items())),
            "runs": run_summaries,
        }
        if args.summary is not None:
            args.summary.parent.mkdir(parents=True, exist_ok=True)
            args.summary.write_text(
                json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
    except (ContentError, ExtensionLoadError, OSError, TypeError, ValueError) as error:
        print(f"development run failed: {error}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print("开发模拟（未准入；不构成正式规则覆盖或强度结论）")
        for item in run_summaries:
            outcome = item["outcome"] if isinstance(item["outcome"], dict) else {}
            stop = outcome.get("stop_reason")
            suffix = f" stop={stop}" if stop is not None else ""
            if item["error"] is not None:
                suffix += f" error={item['error']}"
            print(
                f"  {item['game_id']} seed={item['seed']}: {item['status']}{suffix} "
                f"records={item['records']} decisions={item['decisions']}"
            )
        if args.trace_dir is not None:
            print(f"轨迹目录：{args.trace_dir}")
        if args.summary is not None:
            print(f"汇总已写入：{args.summary}")
    return 0 if all(item.status in _SUCCESS_STATUSES for item in runs) else 1


def _replay_command(args: argparse.Namespace) -> int:
    try:
        document = document_from_json(args.trace.read_text(encoding="utf-8"))
        config = DevelopmentConfig.from_document(document)
        content = _load_content(args.extensions)
        result = run_development_game(config, content=content, replay=document)
    except (
        ContentError,
        ExtensionLoadError,
        KeyError,
        OSError,
        ReplayMismatch,
        TypeError,
        ValueError,
    ) as error:
        print(f"重放失败：{error}", file=sys.stderr)
        return 1
    summary = {
        "mode": "development-not-admitted",
        "status": result.status,
        "records": len(result.trace.records),
        "decisions": len(result.trace.decisions),
        "replay": "consistent",
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(f"重放一致：{args.trace}（{len(document.records)} 条记录，状态 {result.status}）")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "run":
        return _run_command(args)
    return _replay_command(args)


if __name__ == "__main__":
    raise SystemExit(main())
