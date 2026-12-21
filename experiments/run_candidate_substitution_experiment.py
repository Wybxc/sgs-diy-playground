"""Paired one-seat candidate-general substitution development experiment.

Within each legal identity/seat block, only the predeclared focus seat changes
its resolved general definition: the baseline binds display name 曹操 to the
trusted reference ``standard.cao_cao``, while the treatment binds the same
display name to the user-authored ``diy.user_design.cao_cao``. All other seven
seats remain user-authored 董卓, both arms use the same strategy bundle and
budget, and inference is at the independent block level.

This is development evidence only; it does not establish formal admission,
general strength, or balance.
"""

from __future__ import annotations

import argparse
import contextlib
from dataclasses import replace
from pathlib import Path
from typing import Any

from experiments.original_designs.cao_cao import MOU_CI, XIAN_DAO
from experiments.original_designs.cao_cao_strategy import SGS_STRATEGY as CAO_STRATEGY
from experiments.original_designs.dong_zhuo import BAO_XI, BENG_HUAI, JIAN_JI, RU_JING
from experiments.original_designs.dong_zhuo_strategy import SGS_STRATEGY as DONG_STRATEGY
from generals.cao_cao import HUJIA, JIANXIONG
from sgs.contracts.ids import PlayerId
from sgs.rules.sdk.loader import ExtensionLoader
from sgs.simulation.experiment_design import ResearchQuestion, ScenarioBlock
from sgs.simulation.policy_experiment import (
    PolicyExperimentSpec,
    PolicyVariant,
    balanced_identity_blocks,
    run_policy_experiment,
    write_policy_experiment_report,
)
from sgs.simulation.production import DEFAULT_MAX_EFFECTS
from sgs.strategy.content import StrategyLoader
from sgs.strategy.policies import BeliefStructuredPolicy
from sgs.strategy.threat import DEFAULT_PUBLIC_THREAT_MODEL
from sgs.strategy.valuation import DEFAULT_PUBLIC_RESOURCE_MODEL

ROOT = Path(__file__).resolve().parents[1]
GENERALS_DIR = ROOT / "generals"
CAO_SOURCE = ROOT / "experiments" / "original_designs" / "cao_cao.py"
DONG_SOURCE = ROOT / "experiments" / "original_designs" / "dong_zhuo.py"
CAO_STRATEGY_SOURCE = ROOT / "experiments" / "original_designs" / "cao_cao_strategy.py"
DONG_STRATEGY_SOURCE = ROOT / "experiments" / "original_designs" / "dong_zhuo_strategy.py"
OUTPUT_DIR = ROOT / "experiments" / "results" / "candidate_substitution_experiment"
DEFAULT_SEEDS = tuple(range(1, 65))
BASELINE = "reference_standard_cao_cao"
TREATMENT = "candidate_original_cao_cao"
FOCUS_TOKEN = "曹操"
OTHER_GENERAL = "董卓"
_EXPECTED_SKILLS = {
    MOU_CI: "other",
    XIAN_DAO: "active",
    JIANXIONG: "trigger",
    HUJIA: "other",
    BAO_XI: "trigger",
    BENG_HUAI: "trigger",
    JIAN_JI: "trigger",
    RU_JING: "trigger",
}
_EXPECTED_SKILLS_TYPED = {skill: mode for skill, mode in _EXPECTED_SKILLS.items()}


def _substitution_blocks(seeds: tuple[int, ...]) -> tuple[ScenarioBlock, ...]:
    """Keep legal role blocks, put 曹操 only on the rotating focus seat."""

    base = balanced_identity_blocks(
        seeds,
        (OTHER_GENERAL,) * 8,
        prefix="candidate-substitution",
        rotate_rosters=False,
    )
    blocks: list[ScenarioBlock] = []
    for block in base:
        if block.focus_seat is None:
            raise RuntimeError("balanced substitution block lost its focus seat")
        generals = list(block.generals)
        generals[int(block.focus_seat) - 1] = FOCUS_TOKEN
        allocation = dict(block.allocation)
        allocation.update(
            {
                "treatment_factor": "focus_seat_general_definition",
                "focus_display_token": FOCUS_TOKEN,
                "baseline_general_id": "standard.cao_cao",
                "treatment_general_id": "diy.user_design.cao_cao",
                "other_seats_general_id": "diy.user_design.dong_zhuo",
            }
        )
        blocks.append(
            replace(
                block,
                generals=tuple(generals),
                allocation=allocation,
            )
        )
    return tuple(blocks)


def _relative_trace_path(raw_path: str | None) -> str | None:
    if not isinstance(raw_path, str):
        return raw_path
    with contextlib.suppress(ValueError):
        return Path(raw_path).resolve().relative_to(ROOT.resolve()).as_posix()
    return raw_path


def build_report(
    *,
    seeds: tuple[int, ...],
    max_phases: int,
    max_actions: int,
    max_effects: int = DEFAULT_MAX_EFFECTS,
    trace_dir: Path | None = None,
    replay_seed: int | None = None,
) -> dict[str, Any]:
    candidate_content = ExtensionLoader().load_paths([CAO_SOURCE, DONG_SOURCE])
    reference_content = ExtensionLoader().load_paths([GENERALS_DIR, DONG_SOURCE])
    candidate_cao = candidate_content.general(FOCUS_TOKEN)
    reference_cao = reference_content.general(FOCUS_TOKEN)
    if candidate_cao.id != "diy.user_design.cao_cao":
        raise RuntimeError("candidate content did not resolve 曹操 to the user-authored design")
    if reference_cao.id != "standard.cao_cao":
        raise RuntimeError("reference content did not resolve 曹操 to standard.cao_cao")
    if candidate_content.general(OTHER_GENERAL).id != reference_content.general(OTHER_GENERAL).id:
        raise RuntimeError("other seats must resolve to the same general in both arms")

    bundle = StrategyLoader().load_paths([CAO_STRATEGY_SOURCE, DONG_STRATEGY_SOURCE])
    strategy_manifest = {
        "identity_model": "exact-joint-beliefs@1",
        "relationship_model": "standard-victory-side@1",
        "behavior_models": [model.manifest() for model in BeliefStructuredPolicy().behavior_models],
        "public_resource_model": DEFAULT_PUBLIC_RESOURCE_MODEL.manifest(),
        "public_threat_model": DEFAULT_PUBLIC_THREAT_MODEL.manifest(),
    }

    def factory(_game_id: str, _player: PlayerId, _seed: int) -> BeliefStructuredPolicy:
        return BeliefStructuredPolicy(bundle)

    variants = (
        PolicyVariant(
            BASELINE,
            factory,
            description=(
                "focus seat resolves 曹操 to trusted reference standard.cao_cao; "
                "other seven seats are fixed user-authored 董卓"
            ),
            strategy_manifest=strategy_manifest,
            strategy_bundle=bundle,
            content=reference_content,
        ),
        PolicyVariant(
            TREATMENT,
            factory,
            description=(
                "focus seat resolves 曹操 to user-authored diy.user_design.cao_cao; "
                "other seven seats are fixed user-authored 董卓"
            ),
            strategy_manifest=strategy_manifest,
            strategy_bundle=bundle,
            content=candidate_content,
        ),
    )
    question = ResearchQuestion(
        question_id="focus-seat-user-cao-cao-vs-reference-general",
        description=(
            "固定七席原创董卓、合法身份座次块、策略包与预算，仅将预声明焦点席位的"
            "曹操由标准参考曹操替换为作者原创曹操时，焦点座位正常终局宣胜概率是否变化？"
        ),
        factor="focus_seat_general_definition",
        primary_metric="focus_seat_win",
        primary_metric_description=(
            "每个独立场景块只取焦点座位：其所属阵营正常终局宣胜记 1，否则记 0；"
            "平局、capped、失败与未分类终局单独报告，不混作胜负。"
        ),
        inclusion_rule=(
            "全部计划块纳入状态、终局概率及最坏/最好界；主配对仅使用两臂均为"
            "可分类非平局正常终局的块，不把同局八个座位当独立样本。"
        ),
    )
    spec = PolicyExperimentSpec(
        experiment_id="candidate-general-substitution-blocked-development",
        blocks=_substitution_blocks(seeds),
        max_phases=max_phases,
        max_actions=max_actions,
        max_effects=max_effects,
        expected_skills=_EXPECTED_SKILLS_TYPED,
        research_question=question,
        bootstrap_seed=20261222,
        bootstrap_resamples=2000,
    )
    selected_replay = seeds[0] if replay_seed is None and seeds else replay_seed
    report = run_policy_experiment(
        spec,
        variants,
        content=reference_content,
        trace_dir=(OUTPUT_DIR / "traces") if trace_dir is None else trace_dir,
        baseline=BASELINE,
        comparison_pairs=((BASELINE, TREATMENT),),
        replay_seed=selected_replay,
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
        "full_experiment_command": (
            "uv run python -m experiments.run_candidate_substitution_experiment"
        ),
        "small_check_command": (
            "uv run python -m experiments.run_candidate_substitution_experiment "
            "--seeds 1 2 --output-dir /tmp/candidate-substitution-check"
        ),
        "rule_content_sources": {
            BASELINE: [
                GENERALS_DIR.relative_to(ROOT).as_posix(),
                DONG_SOURCE.relative_to(ROOT).as_posix(),
            ],
            TREATMENT: [
                CAO_SOURCE.relative_to(ROOT).as_posix(),
                DONG_SOURCE.relative_to(ROOT).as_posix(),
            ],
        },
        "strategy_content_sources": [
            CAO_STRATEGY_SOURCE.relative_to(ROOT).as_posix(),
            DONG_STRATEGY_SOURCE.relative_to(ROOT).as_posix(),
        ],
        "strategy_contents": [CAO_STRATEGY.name, DONG_STRATEGY.name],
        "design": (
            "predeclared balanced legal identity/seat blocks; one focus seat changes "
            "from reference standard.cao_cao to user-authored diy.user_design.cao_cao; "
            "other seven seats, policy bundle, seed and budget stay fixed; development-not-admitted"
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
    report = build_report(
        seeds=tuple(args.seeds),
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
    print(f"候选角色替换开发实验报告：{args.output_dir / 'summary.md'}")
    print(f"机器可读结果：{args.output_dir / 'report.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
