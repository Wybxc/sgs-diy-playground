"""Blocked development experiment for completing other seats' public cognition.

The two arms share every legal identity block, seed, mixed roster and budget.
Only non-focus seats switch from no authored public cognition to the complete
resolved Cao Cao/Dong Zhuo cognition environment. This is development evidence
about the experiment workflow and policies, not formal admission or balance.
"""

from __future__ import annotations

import argparse
import contextlib
from pathlib import Path
from typing import Any

from experiments.original_designs.cao_cao import MOU_CI
from experiments.original_designs.cao_cao_strategy import MOU_CI_COGNITION
from experiments.original_designs.cao_cao_strategy import SGS_STRATEGY as CAO_STRATEGY
from experiments.original_designs.dong_zhuo import BAO_XI, BENG_HUAI, JIAN_JI, RU_JING
from experiments.original_designs.dong_zhuo_strategy import (
    DONG_ZHUO_CROSS_SKILL_COGNITION,
    JIAN_JI_COGNITION,
)
from experiments.original_designs.dong_zhuo_strategy import SGS_STRATEGY as DONG_STRATEGY
from sgs.contracts.ids import PlayerId
from sgs.rules.sdk.loader import ExtensionLoader
from sgs.simulation.experiment_design import ResearchQuestion
from sgs.simulation.policy_experiment import (
    PolicyExperimentSpec,
    PolicyVariant,
    balanced_identity_blocks,
    run_policy_experiment,
    write_policy_experiment_report,
)
from sgs.simulation.production import DEFAULT_MAX_EFFECTS, PolicyFactory
from sgs.strategy.content import StrategyLoader
from sgs.strategy.policies import BeliefStructuredPolicy

ROOT = Path(__file__).resolve().parents[1]
CAO_SOURCE = ROOT / "experiments" / "original_designs" / "cao_cao.py"
CAO_STRATEGY_SOURCE = ROOT / "experiments" / "original_designs" / "cao_cao_strategy.py"
DONG_SOURCE = ROOT / "experiments" / "original_designs" / "dong_zhuo.py"
DONG_STRATEGY_SOURCE = ROOT / "experiments" / "original_designs" / "dong_zhuo_strategy.py"
OUTPUT_DIR = ROOT / "experiments" / "results" / "mixed_cognition_experiment"
REFERENCE_GENERALS = ("曹操",) * 4 + ("董卓",) * 4
DEFAULT_SEEDS = tuple(range(1, 65))


def _relative_trace_path(raw_path: str | None) -> str | None:
    if not isinstance(raw_path, str):
        return raw_path
    with contextlib.suppress(ValueError):
        return Path(raw_path).resolve().relative_to(ROOT.resolve()).as_posix()
    return raw_path


def _cognition_bundle_manifest(bundle: Any) -> dict[str, Any]:
    manifest = bundle.manifest()
    manifest["environment_fingerprint"] = bundle.cognition_engine().fingerprint
    return manifest


def _variants() -> tuple[PolicyVariant, PolicyVariant]:
    full = StrategyLoader().load_paths([CAO_STRATEGY_SOURCE, DONG_STRATEGY_SOURCE])
    ablated = full.without_cognition(
        MOU_CI_COGNITION.contribution_id,
        JIAN_JI_COGNITION.contribution_id,
        DONG_ZHUO_CROSS_SKILL_COGNITION.contribution_id,
    )
    full_engine = full.cognition_engine()
    ablated_engine = ablated.cognition_engine()

    def variant(name: str, *, other_seats_full: bool) -> PolicyVariant:
        other_bundle = full if other_seats_full else ablated
        other_engine = full_engine if other_seats_full else ablated_engine

        def factory_for_block(block: Any) -> PolicyFactory:
            focus_seat = block.focus_seat

            def factory(
                _game_id: str,
                player: PlayerId,
                _seed: int,
            ) -> BeliefStructuredPolicy:
                if player == focus_seat:
                    return BeliefStructuredPolicy(full, cognition=full_engine)
                return BeliefStructuredPolicy(other_bundle, cognition=other_engine)

            return factory

        return PolicyVariant(
            name,
            lambda _game_id, _player, _seed: BeliefStructuredPolicy(full, cognition=full_engine),
            description=(
                "focus seat keeps complete authored cognition; other seats use "
                + (
                    "the complete authored cognition environment"
                    if other_seats_full
                    else "no authored cognition"
                )
            ),
            block_policy_factory=factory_for_block,
            strategy_manifest={
                "composition": "per_seat_block",
                "focus_seat_environment": _cognition_bundle_manifest(full),
                "other_seats_environment": _cognition_bundle_manifest(other_bundle),
            },
        )

    return (
        variant("other_seats_without_authored_cognition", other_seats_full=False),
        variant("other_seats_full_authored_cognition", other_seats_full=True),
    )


def build_report(
    *,
    seeds: tuple[int, ...],
    max_phases: int,
    max_actions: int,
    max_effects: int = DEFAULT_MAX_EFFECTS,
    trace_dir: Path | None = None,
    replay_seed: int | None = None,
) -> dict[str, Any]:
    content = ExtensionLoader().load_paths([CAO_SOURCE, DONG_SOURCE])
    blocks = balanced_identity_blocks(
        seeds,
        REFERENCE_GENERALS,
        prefix="mixed-cognition",
        rotate_rosters=True,
    )
    question = ResearchQuestion(
        question_id="mixed-roster-other-seat-cognition-completion",
        description=(
            "在固定四曹操四董卓混合阵容与预定义合法身份/座次块中，保持焦点座位公共认知"
            "环境完整，仅为其余七席补全两位作者发布的公开认知启发式时，焦点座位终局宣胜"
            "概率是否变化？"
        ),
        factor="other_seat_authored_public_cognition",
        primary_metric="focus_seat_win",
        primary_metric_description=(
            "每个独立场景块只取预定义焦点座位：其所属阵营正常终局宣胜记 1，否则记 0；"
            "平局、capped、失败与未分类终局单独报告，不混作胜负。"
        ),
        inclusion_rule=(
            "所有预定义场景块均纳入状态、终局概率与最坏/最好界；主配对估计仅使用两臂均"
            "为可分类非平局正常终局的块。每个块为独立分析单位，不把同局八个座位当独立样本；"
            "另按焦点身份与焦点武将分层描述。"
        ),
    )
    spec = PolicyExperimentSpec(
        experiment_id="mixed-roster-cognition-completion-blocked-development",
        blocks=blocks,
        max_phases=max_phases,
        max_actions=max_actions,
        max_effects=max_effects,
        expected_skills={
            MOU_CI: "other",
            BAO_XI: "trigger",
            RU_JING: "trigger",
            BENG_HUAI: "trigger",
            JIAN_JI: "trigger",
        },
        research_question=question,
        bootstrap_seed=20261220,
        bootstrap_resamples=2000,
    )
    control, treatment = _variants()
    first_seed = seeds[0] if replay_seed is None and seeds else replay_seed
    report = run_policy_experiment(
        spec,
        (control, treatment),
        content=content,
        trace_dir=(OUTPUT_DIR / "traces") if trace_dir is None else trace_dir,
        comparison_pairs=(
            ("other_seats_without_authored_cognition", "other_seats_full_authored_cognition"),
        ),
        replay_seed=first_seed,
    )
    for variant in report["variants"].values():
        for run in variant["runs"]:
            run["trace_path"] = _relative_trace_path(run.get("trace_path"))
    for comparison in (
        *report["paired_comparisons"],
        *report["comparisons"].values(),
    ):
        primary = comparison.get("block_primary_analysis")
        if not isinstance(primary, dict):
            continue
        for row in primary["blocks"]:
            for arm in ("baseline", "treatment"):
                row[arm]["trace_path"] = _relative_trace_path(row[arm].get("trace_path"))
    report["reproduction"] = {
        "full_experiment_command": "uv run python -m experiments.run_mixed_cognition_experiment",
        "small_check_command": (
            "uv run python -m experiments.run_mixed_cognition_experiment "
            "--seeds 1 2 --output-dir /tmp/mixed-cognition-check"
        ),
        "rule_content_sources": [
            CAO_SOURCE.relative_to(ROOT).as_posix(),
            DONG_SOURCE.relative_to(ROOT).as_posix(),
        ],
        "strategy_content_sources": [
            CAO_STRATEGY_SOURCE.relative_to(ROOT).as_posix(),
            DONG_STRATEGY_SOURCE.relative_to(ROOT).as_posix(),
        ],
        "strategy_contents": [CAO_STRATEGY.name, DONG_STRATEGY.name],
        "design": (
            "predeclared balanced legal identity/seat blocks; multi-arm paired factor "
            "changes only non-focus-seat authored public cognition; one focus-seat "
            "primary outcome per independent block; development-not-admitted"
        ),
    }
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, nargs="+", default=list(DEFAULT_SEEDS))
    parser.add_argument("--max-phases", type=int, default=384)
    parser.add_argument("--max-actions", type=int, default=1000)
    parser.add_argument("--max-effects", type=int, default=DEFAULT_MAX_EFFECTS)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    parser.add_argument("--replay-seed", type=int, default=None)
    args = parser.parse_args()
    seeds = tuple(args.seeds)
    report = build_report(
        seeds=seeds,
        max_phases=args.max_phases,
        max_actions=args.max_actions,
        max_effects=args.max_effects,
        trace_dir=args.output_dir / "traces",
        replay_seed=args.replay_seed,
    )
    write_policy_experiment_report(
        report,
        json_path=args.output_dir / "report.json",
        markdown_path=args.output_dir / "summary.md",
    )
    print(f"混合阵容认知补全开发实验报告：{args.output_dir / 'summary.md'}")
    print(f"机器可读结果：{args.output_dir / 'report.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
