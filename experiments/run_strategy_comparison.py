"""Fixed-seed development comparison of strategy baselines and cognition ablation.

Usage:
    uv run python experiments/run_strategy_comparison.py

All outputs are development-not-admitted. Differences validate tooling and
policy behavior on this workload, not formal game balance or strength.
"""

from __future__ import annotations

import argparse
import contextlib
from pathlib import Path
from typing import Any

from experiments.original_designs.cao_cao import MOU_CI
from experiments.original_designs.cao_cao_strategy import SGS_STRATEGY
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
from sgs.strategy.policies import BeliefStructuredPolicy, CognitiveStructuredPolicy
from sgs.strategy.threat import DEFAULT_PUBLIC_THREAT_MODEL, PublicThreatModel
from sgs.strategy.valuation import DEFAULT_PUBLIC_RESOURCE_MODEL

ROOT = Path(__file__).resolve().parents[1]
CAO_SOURCE = ROOT / "experiments" / "original_designs" / "cao_cao.py"
CAO_STRATEGY_SOURCE = ROOT / "experiments" / "original_designs" / "cao_cao_strategy.py"
OUTPUT_DIR = ROOT / "experiments" / "results" / "strategy_comparison"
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
    ("cognitive_no_cognition", "cognitive_without_resource"),
    ("cognitive_without_resource", "cognitive_with_cognition"),
    ("belief_no_threat", "belief_with_cognition"),
    ("belief_no_pressure_floor", "belief_with_cognition"),
    ("belief_no_behavior", "belief_with_cognition"),
    ("recommended_cao_cao_without_cognition", "recommended_cao_cao"),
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
    content = ExtensionLoader().load_paths([CAO_SOURCE])
    bundle = StrategyLoader().load_paths([CAO_STRATEGY_SOURCE])
    ablated = StrategyBundle(
        packages=bundle.packages,
        contributions=(),
        recommendations=bundle.recommendations,
    )
    general_id = content.general("曹操").id
    general_ids_by_seat = {PlayerId(seat): general_id for seat in range(1, 9)}
    no_pressure_floor_threat = PublicThreatModel(version="2", pressure_floor_weight=0.0)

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
            "cognitive_no_cognition",
            lambda _game_id, _player, _seed: CognitiveStructuredPolicy(
                ablated,
                resource_model=None,
            ),
            description=(
                "same cognitive policy with both authored cognition and public resource "
                "heuristics removed as ablation"
            ),
            strategy_bundle=ablated,
            strategy_manifest={"public_resource_model": None},
        ),
        PolicyVariant(
            "cognitive_without_resource",
            lambda _game_id, _player, _seed: CognitiveStructuredPolicy(
                bundle,
                resource_model=None,
            ),
            description="authored public skill cognition without public resource valuation",
            strategy_bundle=bundle,
            strategy_manifest={"public_resource_model": None},
        ),
        PolicyVariant(
            "cognitive_with_cognition",
            lambda _game_id, _player, _seed: CognitiveStructuredPolicy(bundle),
            description=(
                "generic structured policy consuming public skill cognition and "
                "versioned public resource heuristics"
            ),
            strategy_bundle=bundle,
            strategy_manifest={"public_resource_model": DEFAULT_PUBLIC_RESOURCE_MODEL.manifest()},
        ),
        PolicyVariant(
            "belief_no_behavior",
            lambda _game_id, _player, _seed: BeliefStructuredPolicy(
                bundle,
                behavior_models=(),
            ),
            description=(
                "legal-observation joint identity beliefs without public behavior evidence"
            ),
            strategy_bundle=bundle,
            strategy_manifest={
                "identity_model": "exact-joint-beliefs@1",
                "relationship_model": "standard-victory-side@1",
                "behavior_models": [],
                "public_resource_model": DEFAULT_PUBLIC_RESOURCE_MODEL.manifest(),
                "public_threat_model": DEFAULT_PUBLIC_THREAT_MODEL.manifest(),
            },
        ),
        PolicyVariant(
            "belief_no_threat",
            lambda _game_id, _player, _seed: BeliefStructuredPolicy(
                bundle,
                threat_model=None,
            ),
            description=(
                "legal-observation joint identity beliefs and behavior without "
                "public threat or survival heuristics"
            ),
            strategy_bundle=bundle,
            strategy_manifest={
                "identity_model": "exact-joint-beliefs@1",
                "relationship_model": "standard-victory-side@1",
                "behavior_models": [
                    model.manifest() for model in BeliefStructuredPolicy().behavior_models
                ],
                "public_resource_model": DEFAULT_PUBLIC_RESOURCE_MODEL.manifest(),
                "public_threat_model": None,
            },
        ),
        PolicyVariant(
            "belief_no_pressure_floor",
            lambda _game_id, _player, _seed: BeliefStructuredPolicy(
                bundle,
                threat_model=no_pressure_floor_threat,
            ),
            description=(
                "joint identity and behavior beliefs with public threat targeting but "
                "no hostile-pressure floor on survival risk"
            ),
            strategy_bundle=bundle,
            strategy_manifest={
                "identity_model": "exact-joint-beliefs@1",
                "relationship_model": "standard-victory-side@1",
                "behavior_models": [
                    model.manifest() for model in BeliefStructuredPolicy().behavior_models
                ],
                "public_resource_model": DEFAULT_PUBLIC_RESOURCE_MODEL.manifest(),
                "public_threat_model": no_pressure_floor_threat.manifest(),
            },
        ),
        PolicyVariant(
            "belief_with_cognition",
            lambda _game_id, _player, _seed: BeliefStructuredPolicy(bundle),
            description=(
                "legal-observation joint identity beliefs from public behavior plus "
                "public skill cognition"
            ),
            strategy_bundle=bundle,
            strategy_manifest={
                "identity_model": "exact-joint-beliefs@1",
                "relationship_model": "standard-victory-side@1",
                "behavior_models": [
                    model.manifest() for model in BeliefStructuredPolicy().behavior_models
                ],
                "public_resource_model": DEFAULT_PUBLIC_RESOURCE_MODEL.manifest(),
                "public_threat_model": DEFAULT_PUBLIC_THREAT_MODEL.manifest(),
            },
        ),
        PolicyVariant(
            "recommended_cao_cao_without_cognition",
            seat_policy_factory(
                ablated,
                general_ids_by_seat=general_ids_by_seat,
                fallback=structured_policy_factory,
            ),
            description=(
                "author-recommended general policy with authored cognition removed from "
                "the resolved strategy bundle"
            ),
            strategy_bundle=ablated,
            strategy_manifest={"public_resource_model": DEFAULT_PUBLIC_RESOURCE_MODEL.manifest()},
        ),
        PolicyVariant(
            "recommended_cao_cao",
            seat_policy_factory(
                bundle,
                general_ids_by_seat=general_ids_by_seat,
                fallback=structured_policy_factory,
            ),
            description="author-recommended general policy bound by stable general id",
            strategy_bundle=bundle,
            strategy_manifest={"public_resource_model": DEFAULT_PUBLIC_RESOURCE_MODEL.manifest()},
        ),
    )
    spec = PolicyExperimentSpec(
        experiment_id="cao-cao-strategy-comparison-development",
        seeds=seeds,
        generals=("曹操",) * 8,
        roles=ROSTER,
        max_phases=max_phases,
        max_actions=max_actions,
        max_effects=max_effects,
        expected_skills={MOU_CI: "other"},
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
        "full_experiment_command": "uv run python experiments/run_strategy_comparison.py",
        "single_seed_command_pattern": (
            "uv run python experiments/run_strategy_comparison.py "
            "--seeds <seed> --output-dir /tmp/strategy-check"
        ),
        "rule_content_source": CAO_SOURCE.relative_to(ROOT).as_posix(),
        "strategy_content_source": CAO_STRATEGY_SOURCE.relative_to(ROOT).as_posix(),
        "strategy_content": SGS_STRATEGY.name,
        "comparison_pairs": [
            {"baseline": baseline, "treatment": treatment}
            for baseline, treatment in COMPARISON_PAIRS
        ],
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
    print(f"策略开发实验报告：{args.output_dir / 'summary.md'}")
    print(f"机器可读结果：{args.output_dir / 'report.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
