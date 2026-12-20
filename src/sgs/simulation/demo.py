from __future__ import annotations

import argparse
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

from sgs.contracts.ids import PlayerId
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord, TraceDocument
from sgs.rules.fixture.package import fixture_bundle
from sgs.strategy.policies import DemoPolicy
from sgs.trace.replay import ReplayMismatch
from sgs.trace.serde import document_from_json, document_to_json

from .runner import FixtureConfig, replay_fixture, run_fixture_game


def _parser() -> argparse.ArgumentParser:
    names = tuple(general.name for general in fixture_bundle().generals)
    parser = argparse.ArgumentParser(
        prog="sgs-demo",
        description=(
            "Run or replay the non-official runtime fixture. Output is never a strength report."
        ),
    )
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--first", choices=names, default="孙权")
    parser.add_argument("--second", choices=names, default="夏侯惇")
    parser.add_argument("--trace-out", type=Path, help="write the full trace JSON here")
    parser.add_argument(
        "--replay", type=Path, help="replay an existing trace instead of simulating"
    )
    return parser


def summarize(document: TraceDocument) -> str:
    events = [record for record in document.records if isinstance(record, EventRecord)]
    decisions = [record for record in document.records if isinstance(record, DecisionRecord)]
    skill_uses = Counter(
        str(record.skill)
        for record in document.records
        if isinstance(record, InvocationRecord) and record.status == "committed"
    )
    outcome = document.outcome or {}
    winner = outcome.get("winner")
    lines = [
        "非官方运行时夹具对局；不构成规则完整性或强度结论。",
        f"对局 {document.game_id}，种子 {document.seed}，规则 {document.rules_version}",
        f"结果：{'平局/无胜者' if winner is None else '玩家 ' + str(winner) + ' 获胜（最后存活）'}",
        f"轨迹：{len(document.records)} 条记录，{len(decisions)} 次决策，"
        f"{len(document.chances)} 次随机请求，{len(events)} 个事件",
        "技能提交发动："
        + (", ".join(f"{key}×{value}" for key, value in sorted(skill_uses.items())) or "无"),
        "判定次数：" + str(sum(1 for event in events if event.timing == "judgment")),
    ]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.replay is not None:
        try:
            document = document_from_json(args.replay.read_text(encoding="utf-8"))
            replay_fixture(document)
        except (OSError, ValueError, ReplayMismatch) as error:
            print(f"重放失败：{error}", file=sys.stderr)
            return 1
        print(f"重放一致：{args.replay}（{len(document.records)} 条记录）")
        return 0

    config = FixtureConfig(
        seed=args.seed,
        game_id=f"demo-{args.first}-{args.second}-{args.seed}",
        generals=(args.first, args.second),
    )
    policies = {PlayerId(1): DemoPolicy(1), PlayerId(2): DemoPolicy(2)}
    result = run_fixture_game(config, policies)
    print(summarize(result.document))
    if args.trace_out is not None:
        args.trace_out.write_text(document_to_json(result.document, indent=2), encoding="utf-8")
        print(f"轨迹已写入：{args.trace_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
