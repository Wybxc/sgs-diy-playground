"""Shared runner for paired public-resource ablations over saved production traces."""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any

from sgs.contracts.trace import TraceDocument
from sgs.rules.sdk.loader import ExtensionLoader
from sgs.simulation.experiment_design import _bootstrap_mean_ci
from sgs.simulation.policy_experiment import (
    PolicyExperimentSpec,
    PolicyVariant,
    run_policy_experiment,
)
from sgs.simulation.trace_integrity import first_choice_difference as _first_difference
from sgs.strategy.content import StrategyLoader
from sgs.strategy.policies import BeliefStructuredPolicy
from sgs.strategy.valuation import PublicResourceModel
from sgs.trace.serde import document_from_json

ROOT = Path(__file__).resolve().parents[1]
DESIGNS = ROOT / "experiments/original_designs"
NAMES = ("cao_cao", "dong_zhuo", "guo_jia")
ARMS = ("baseline", "planned")
RESAMPLES = 4000


@dataclass(frozen=True)
class ResponseExperiment:
    identifier: str
    schema: str
    plan: Path
    roster: tuple[str, ...]
    development: tuple[int, ...]
    evaluation: tuple[int, ...]
    replay_seed: int
    bootstrap_seed: int
    primary: str
    factor: str
    check_first_window: bool
    model: Callable[[bool], PublicResourceModel]
    observe: Callable[[TraceDocument], dict[str, Any]]
    aggregate: Callable[[list[dict[str, Any]], str], dict[str, Any]]

    switch_seat: int | None = None
    resamples: int = RESAMPLES
    telemetry_fields: tuple[str, ...] = ()
    verify_pair: Callable[[dict[str, Any]], None] | None = None

    def __post_init__(self) -> None:
        if self.switch_seat is not None and (
            type(self.switch_seat) is not int or not 1 <= self.switch_seat <= len(self.roster)
        ):
            raise ValueError("invalid treatment seat")
        if type(self.resamples) is not int or self.resamples <= 0:
            raise ValueError("resamples must be a positive integer")

    def stage(self, seeds: tuple[int, ...]) -> str:
        if (
            not seeds
            or len(set(seeds)) != len(seeds)
            or set(self.development) & set(self.evaluation)
        ):
            raise ValueError("duplicate, empty or overlapping seed sets")
        if seeds == self.evaluation:
            return "evaluation"
        if not set(seeds).issubset(self.development):
            raise ValueError("use only development seeds or the exact preregistered evaluation set")
        return "development"


def _variants(spec: ResponseExperiment) -> tuple[PolicyVariant, ...]:
    bundle = StrategyLoader().load_paths([DESIGNS / f"{name}_strategy.py" for name in NAMES])

    def variant(name: str, enabled: bool) -> PolicyVariant:
        model = spec.model(enabled)
        common = spec.model(False)
        manifest: dict[str, Any] = {"response_model": model.manifest()}
        if spec.switch_seat is not None:
            manifest.update(switch_seat=spec.switch_seat, other_seats=common.manifest())
        return PolicyVariant(
            name,
            lambda _game, player, _seed: BeliefStructuredPolicy(
                bundle,
                resource_model=(
                    model if spec.switch_seat is None or player == spec.switch_seat else common
                ),
            ),
            strategy_bundle=bundle,
            strategy_manifest=manifest,
        )

    off, on = (spec.model(flag).manifest() for flag in (False, True))
    if (
        off.get(spec.factor) is not False
        or on.get(spec.factor) is not True
        or off | {spec.factor: True} != on
    ):
        raise ValueError("expected exactly the declared resource-model switch to differ")
    return variant(ARMS[0], False), variant(ARMS[1], True)


def _entry(
    design: ResponseExperiment, entry: dict[str, Any], root: Path
) -> tuple[dict[str, Any], TraceDocument]:
    file = Path(entry["trace_path"])
    raw = file.read_bytes()
    document = document_from_json(raw.decode())
    if entry["seed"] != document.seed or entry["game_id"] != document.game_id:
        raise ValueError("trace locator differs from recorded run")
    observed = design.observe(document)
    for key in design.telemetry_fields:
        if key in observed:
            raise ValueError(f"policy field would overwrite trace evidence: {key}")
        observed[key] = entry["policy_telemetry"][key]
    if entry["status"] != (document.outcome or {}).get("status"):
        raise ValueError("trace outcome differs from run status")
    return {
        **observed,
        "trace_path": file.relative_to(root).as_posix(),
        "sha256": sha256(raw).hexdigest(),
        "run_status": entry["status"],
        "error": entry["error"],
        "decisions": len(document.decisions),
        "records": len(document.records),
        "victory": (document.outcome or {}).get("victory"),
    }, document


def paired_comparison(design: ResponseExperiment, pairs: list[dict[str, Any]]) -> dict[str, Any]:
    paired = [p for p in pairs if p["included"]]
    estimates = {}
    if paired:
        for key in paired[0]["baseline"]["metrics"]:
            diffs = [p["planned"]["metrics"][key] - p["baseline"]["metrics"][key] for p in paired]
            estimates[key] = {
                "mean_difference": sum(diffs) / len(diffs),
                "paired_95_interval": _bootstrap_mean_ci(
                    diffs, seed=design.bootstrap_seed, resamples=design.resamples
                ),
                "negative": sum(v < 0 for v in diffs),
                "zero": diffs.count(0),
                "positive": sum(v > 0 for v in diffs),
            }
    return {
        "planned_pairs": len(pairs),
        "included_pairs": len(paired),
        "first_choice_changes": sum(p["first_difference"] is not None for p in paired),
        "different_winners": sum(
            p["baseline"]["victory"]["winners"] != p["planned"]["victory"]["winners"]
            for p in paired
        ),
        "estimates": estimates,
        "arms": {a: design.aggregate(paired, a) for a in ARMS} if paired else {},
    }


def paired_report(
    design: ResponseExperiment, *, seeds: tuple[int, ...], output_dir: Path
) -> dict[str, Any]:
    stage = design.stage(seeds)
    content = ExtensionLoader().load_paths(
        [ROOT / "generals", *(DESIGNS / f"{n}.py" for n in NAMES)]
    )
    spec = PolicyExperimentSpec(
        experiment_id=design.identifier,
        seeds=seeds,
        generals=design.roster,
        max_phases=384,
        max_actions=1000,
        bootstrap_seed=design.bootstrap_seed,
        bootstrap_resamples=design.resamples,
    )
    variants = _variants(design)
    full = run_policy_experiment(
        spec,
        variants,
        content=content,
        trace_dir=output_dir / "traces",
        baseline=ARMS[0],
        replay_seed=design.replay_seed if design.replay_seed in seeds else seeds[0],
    )
    pairs = []
    for i, seed in enumerate(seeds):
        games = {}
        pair: dict[str, Any] = {"seed": seed, "first_difference": None}
        for name in ARMS:
            entry = full["variants"][name]["runs"][i]
            pair[name], games[name] = _entry(design, entry, output_dir)
            if pair[name]["seed"] != seed:
                raise ValueError("paired run order differs from protocol")
        pair["included"] = all(pair[arm]["status"] == "observed" for arm in ARMS)
        left, right = games["baseline"], games["planned"]
        if design.switch_seat is not None:
            seats = {str(j) for j in range(1, len(design.roster) + 1)}
            if (
                set(left.policies) != seats
                or set(right.policies) != seats
                or {player for player in seats if left.policies[player] != right.policies[player]}
                != {str(design.switch_seat)}
            ):
                raise ValueError("observed policy versions disagree with the treatment seat")
        if pair["included"] or all(
            pair[a]["run_status"] in {"development-terminal", "capped"} for a in ARMS
        ):
            pair["first_difference"] = _first_difference(left, right)
        if pair["included"] and pair["first_difference"] is not None:
            seq = pair["first_difference"]
            if design.check_first_window and not all(
                seq in {w["locator"]["seq"] for w in pair[a]["windows"]} for a in ARMS
            ):
                raise ValueError("first difference is not an observed study opportunity")
        if design.verify_pair is not None:
            design.verify_pair(pair)
        pairs.append(pair)
    return {
        "schema": design.schema,
        "stage": stage,
        "plan_sha256": sha256(design.plan.read_bytes()).hexdigest(),
        "primary": design.primary,
        "contrast": (
            "planned minus baseline, paired by seed, all seats switch"
            if design.switch_seat is None
            else f"planned minus baseline, paired by seed, only seat {design.switch_seat} switches"
        ),
        **{
            k: full[k]
            for k in (
                "mode",
                "admitted",
                "config",
                "provenance",
                "content",
                "replay_verification",
                "status_totals",
            )
        },
        "strategies": {
            name: {
                k: full["variants"][name][k]
                for k in ("strategy_manifest", "policy_versions_observed")
            }
            for name in ARMS
        },
        "comparison": paired_comparison(design, pairs),
        "pairs": pairs,
    }


def run_study(design: ResponseExperiment) -> int:
    parser = argparse.ArgumentParser(description=design.identifier)
    parser.add_argument("--stage", choices=("development", "evaluation"), default="development")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    output = args.output_dir / "summary.json"
    if output.exists() or (args.output_dir / "traces").exists():
        parser.error("use a fresh output directory for each stage and implementation")
    report = paired_report(
        design,
        seeds=design.evaluation if args.stage == "evaluation" else design.development,
        output_dir=args.output_dir,
    )
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(output, report["status_totals"], report["comparison"]["estimates"].get(design.primary))
    return 0 if report["comparison"]["included_pairs"] == len(report["pairs"]) else 1
