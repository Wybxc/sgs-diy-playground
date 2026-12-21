"""Fixed-seed development comparison of two authored designs in one roster.

Usage:
    uv run python -m experiments.run_mixed_strategy_comparison

All outputs are development-not-admitted. Cao Cao is a partial public draft;
Dong Zhuo implements all four clauses of the user snapshot but still carries
one recorded interpretation boundary. Differences validate strategy
composition and reporting, not formal balance or complete-character strength.
"""

from __future__ import annotations

import argparse
import contextlib
from pathlib import Path
from typing import Any

from experiments.original_designs.cao_cao import MOU_CI
from experiments.original_designs.cao_cao_strategy import SGS_STRATEGY as CAO_STRATEGY
from experiments.original_designs.dong_zhuo import BAO_XI, BENG_HUAI, JIAN_JI, RU_JING
from experiments.original_designs.dong_zhuo_strategy import SGS_STRATEGY as DONG_STRATEGY
from sgs.contracts.ids import PlayerId
from sgs.rules.identity import Role
from sgs.rules.sdk.loader import ExtensionLoader
from sgs.simulation.policy_experiment import (
    PolicyExperimentSpec,
    PolicyVariant,
    run_policy_experiment,
    write_policy_experiment_report,
)
from sgs.simulation.production import (
    DEFAULT_MAX_EFFECTS,
    structured_policy_factory,
    uniform_policy_factory,
)
from sgs.strategy.content import StrategyBundle, StrategyLoader, seat_policy_factory
from sgs.strategy.policies import BeliefStructuredPolicy
from sgs.strategy.threat import DEFAULT_PUBLIC_THREAT_MODEL
from sgs.strategy.valuation import DEFAULT_PUBLIC_RESOURCE_MODEL

ROOT = Path(__file__).resolve().parents[1]
CAO_SOURCE = ROOT / "experiments" / "original_designs" / "cao_cao.py"
CAO_STRATEGY_SOURCE = ROOT / "experiments" / "original_designs" / "cao_cao_strategy.py"
DONG_SOURCE = ROOT / "experiments" / "original_designs" / "dong_zhuo.py"
DONG_STRATEGY_SOURCE = ROOT / "experiments" / "original_designs" / "dong_zhuo_strategy.py"
OUTPUT_DIR = ROOT / "experiments" / "results" / "mixed_strategy_comparison"
GENERALS = ("曹操", "曹操", "曹操", "曹操", "董卓", "董卓", "董卓", "董卓")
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
COMPARISON_PAIRS: tuple[tuple[str, str], ...] = (
    ("structured", "belief_with_cognition"),
    ("structured", "recommended_authors"),
    (
        "recommended_authors_without_cognition",
        "recommended_authors",
    ),
    ("belief_with_cognition", "recommended_authors"),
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
    bundle = StrategyLoader().load_paths([CAO_STRATEGY_SOURCE, DONG_STRATEGY_SOURCE])
    ablated = StrategyBundle(
        packages=bundle.packages,
        contributions=(),
        recommendations=bundle.recommendations,
    )
    general_ids_by_seat = {
        PlayerId(seat): content.general(name).id for seat, name in enumerate(GENERALS, start=1)
    }
    belief_manifest = {
        "identity_model": "exact-joint-beliefs@1",
        "relationship_model": "standard-victory-side@1",
        "behavior_models": [model.manifest() for model in BeliefStructuredPolicy().behavior_models],
        "public_resource_model": DEFAULT_PUBLIC_RESOURCE_MODEL.manifest(),
        "public_threat_model": DEFAULT_PUBLIC_THREAT_MODEL.manifest(),
    }
    variants = (
        PolicyVariant(
            "uniform",
            uniform_policy_factory,
            description="uniform private-RNG legal sampling baseline",
            scenario_policy="uniform",
        ),
        PolicyVariant(
            "structured",
            structured_policy_factory,
            description="existing structured-action deterministic baseline",
        ),
        PolicyVariant(
            "belief_with_cognition",
            lambda _game_id, _player, _seed: BeliefStructuredPolicy(bundle),
            description=(
                "generic joint-belief policy consuming both authors' public skill cognition"
            ),
            strategy_bundle=bundle,
            strategy_manifest=belief_manifest,
        ),
        PolicyVariant(
            "recommended_authors_without_cognition",
            seat_policy_factory(
                ablated,
                general_ids_by_seat=general_ids_by_seat,
                fallback=structured_policy_factory,
            ),
            description=(
                "each author's recommended strategy with authored cognition removed from "
                "the resolved bundle"
            ),
            strategy_bundle=ablated,
            strategy_manifest={"public_resource_model": DEFAULT_PUBLIC_RESOURCE_MODEL.manifest()},
        ),
        PolicyVariant(
            "recommended_authors",
            seat_policy_factory(
                bundle,
                general_ids_by_seat=general_ids_by_seat,
                fallback=structured_policy_factory,
            ),
            description=(
                "author-recommended policy selected per stable general id for both designs"
            ),
            strategy_bundle=bundle,
            strategy_manifest={"public_resource_model": DEFAULT_PUBLIC_RESOURCE_MODEL.manifest()},
        ),
    )
    spec = PolicyExperimentSpec(
        experiment_id="mixed-original-designs-strategy-comparison-development",
        seeds=seeds,
        generals=GENERALS,
        roles=ROSTER,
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
    )
    report = run_policy_experiment(
        spec,
        variants,
        content=content,
        trace_dir=(OUTPUT_DIR / "traces") if trace_dir is None else trace_dir,
        baseline="structured",
        comparison_pairs=COMPARISON_PAIRS,
        replay_seed=replay_seed,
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
        "full_experiment_command": "uv run python -m experiments.run_mixed_strategy_comparison",
        "single_seed_command_pattern": (
            "uv run python -m experiments.run_mixed_strategy_comparison "
            "--seeds <seed> --output-dir /tmp/mixed-strategy-check"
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
        "comparison_pairs": [
            {"baseline": baseline, "treatment": treatment}
            for baseline, treatment in COMPARISON_PAIRS
        ],
        "content_scope": (
            "partial user-authored Cao Cao draft and complete-snapshot user-authored "
            "Dong Zhuo development implementation; development-not-admitted"
        ),
    }
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, nargs="+", default=list(range(1, 9)))
    parser.add_argument("--max-phases", type=int, default=384)
    parser.add_argument("--max-actions", type=int, default=1000)
    parser.add_argument("--max-effects", type=int, default=DEFAULT_MAX_EFFECTS)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    parser.add_argument("--replay-seed", type=int, default=None)
    args = parser.parse_args()
    seeds = tuple(args.seeds)
    replay_seed = args.replay_seed
    if replay_seed is None and seeds:
        replay_seed = seeds[0]
    report = build_report(
        seeds=seeds,
        max_phases=args.max_phases,
        max_actions=args.max_actions,
        max_effects=args.max_effects,
        trace_dir=args.output_dir / "traces",
        replay_seed=replay_seed,
    )
    write_policy_experiment_report(
        report,
        json_path=args.output_dir / "report.json",
        markdown_path=args.output_dir / "summary.md",
    )
    print(f"混合策略开发实验报告：{args.output_dir / 'summary.md'}")
    print(f"机器可读结果：{args.output_dir / 'report.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
