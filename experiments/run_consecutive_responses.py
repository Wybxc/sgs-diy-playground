"""Paired natural games for the predeclared consecutive-response resource check."""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from typing import Any

from sgs.contracts.trace import DecisionRecord, TraceDocument
from sgs.rules.sdk.loader import ExtensionLoader
from sgs.simulation.experiment_design import _bootstrap_mean_ci
from sgs.simulation.policy_experiment import (
    PolicyExperimentSpec,
    PolicyVariant,
    run_policy_experiment,
)
from sgs.simulation.response_evidence import response_payment_report
from sgs.strategy.content import StrategyLoader
from sgs.strategy.policies import BeliefStructuredPolicy
from sgs.strategy.valuation import PublicResourceModel
from sgs.trace.serde import document_from_json

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "experiments/plans/consecutive_responses.md"
DESIGNS = ROOT / "experiments/original_designs"
NAMES = ("cao_cao", "dong_zhuo", "guo_jia")
ROSTER = (
    *(f"diy.user_design.{name}" for name in NAMES),
    "刘备",
    "马超",
    "大乔",
    "吕布",
    "华佗",
)
DEVELOPMENT = tuple(range(1227030, 1227054))
EVALUATION = tuple(range(1227200, 1227264))
ARMS = ("baseline", "planned")
PRIMARY = "partial_then_loss"
BOOTSTRAP_SEED = 1227199
RESAMPLES = 4000


def _variants() -> tuple[PolicyVariant, ...]:
    bundle = StrategyLoader().load_paths([DESIGNS / f"{name}_strategy.py" for name in NAMES])

    def variant(name: str, enabled: bool) -> PolicyVariant:
        model = PublicResourceModel(plan_consecutive_responses=enabled)
        return PolicyVariant(
            name,
            lambda _game, _player, _seed: BeliefStructuredPolicy(bundle, resource_model=model),
            strategy_bundle=bundle,
            strategy_manifest={"response_model": model.manifest()},
        )

    return variant(ARMS[0], False), variant(ARMS[1], True)


def _first_difference(left: TraceDocument, right: TraceDocument) -> int | None:
    """Require identical setup and opportunities until a different actual choice."""

    if (
        left.seed != right.seed
        or left.scenario != right.scenario
        or left.initial_state != right.initial_state
        or left.rules_version != right.rules_version
        or left.schema_version != right.schema_version
    ):
        raise ValueError("paired game configurations or initial states differ")
    for before, after in zip(left.records, right.records, strict=False):
        if before == after:
            continue
        if (
            isinstance(before, DecisionRecord)
            and isinstance(after, DecisionRecord)
            and before.accepted
            and after.accepted
            and replace(before, selected=after.selected) == after
        ):
            return before.seq
        raise ValueError(f"uncontrolled first divergence at {before.seq}")
    if (
        len(left.records) != len(right.records)
        or left.final_state != right.final_state
        or left.outcome != right.outcome
    ):
        raise ValueError("paired traces diverge without an observed choice")
    return None


def _entry(entry: dict[str, Any], root: Path) -> tuple[dict[str, Any], TraceDocument]:
    file = Path(entry["trace_path"])
    raw = file.read_bytes()
    document = document_from_json(raw.decode())
    if entry["seed"] != document.seed or entry["game_id"] != document.game_id:
        raise ValueError("trace locator differs from recorded run")
    observed = response_payment_report(document)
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


def _aggregate(pairs: list[dict[str, Any]], arm: str) -> dict[str, Any]:
    totals: Counter[str] = Counter()
    strata: dict[str, dict[str, Counter[str]]] = {
        field: defaultdict(Counter) for field in ("player", "general", "role", "purpose")
    }
    for pair in pairs:
        game = pair[arm]
        totals.update(game["metrics"])
        for row in game["windows"]:
            for key, groups in strata.items():
                counts = groups[str(row[key])]
                counts[row["result"]] += 1
                counts["opportunities"] += 1
                counts["direct_hp_loss"] += row["lost_health"]
                counts["materials"] += len(row["materials"])
                counts["direct_discards"] += len(row["direct_discards"])
                counts["damage_prevented"] += int(row["prevented_seq"] is not None)
    return {"totals": dict(totals), "by": strata}


def _compare(pairs: list[dict[str, Any]]) -> dict[str, Any]:
    paired = [p for p in pairs if p["included"]]
    estimates = {}
    if paired:
        for key in paired[0]["baseline"]["metrics"]:
            diffs = [p["planned"]["metrics"][key] - p["baseline"]["metrics"][key] for p in paired]
            estimates[key] = {
                "mean_difference": sum(diffs) / len(diffs),
                "paired_95_interval": _bootstrap_mean_ci(
                    diffs, seed=BOOTSTRAP_SEED, resamples=RESAMPLES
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
        "arms": {a: _aggregate(paired, a) for a in ARMS} if paired else {},
    }


def build_report(*, seeds: tuple[int, ...], output_dir: Path) -> dict[str, Any]:
    content = ExtensionLoader().load_paths(
        [ROOT / "generals", *(DESIGNS / f"{n}.py" for n in NAMES)]
    )
    spec = PolicyExperimentSpec(
        experiment_id="consecutive-responses-v1",
        seeds=seeds,
        generals=ROSTER,
        max_phases=384,
        max_actions=1000,
        bootstrap_seed=BOOTSTRAP_SEED,
        bootstrap_resamples=RESAMPLES,
    )
    variants = _variants()
    full = run_policy_experiment(
        spec,
        variants,
        content=content,
        trace_dir=output_dir / "traces",
        baseline=ARMS[0],
        replay_seed=1227032 if 1227032 in seeds else seeds[0],
    )
    pairs = []
    for i, seed in enumerate(seeds):
        games = {}
        pair: dict[str, Any] = {"seed": seed, "first_difference": None}
        for name in ARMS:
            entry = full["variants"][name]["runs"][i]
            pair[name], games[name] = _entry(entry, output_dir)
            if pair[name]["seed"] != seed:
                raise ValueError("paired run order differs from protocol")
        pair["included"] = all(pair[arm]["status"] == "observed" for arm in ARMS)
        if pair["included"]:
            pair["first_difference"] = _first_difference(games["baseline"], games["planned"])
        pairs.append(pair)
    return {
        "schema": "sgs.consecutive-response-comparison/1",
        "stage": "evaluation" if seeds == EVALUATION else "development",
        "plan_sha256": sha256(PLAN.read_bytes()).hexdigest(),
        "primary": PRIMARY,
        "contrast": "planned minus baseline, paired by seed, all seats switch",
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
        "comparison": _compare(pairs),
        "pairs": pairs,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("development", "evaluation"), default="development")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    output = args.output_dir / "summary.json"
    if output.exists() and json.loads(output.read_text()).get("stage") != args.stage:
        parser.error("keep development and evaluation evidence in different directories")
    report = build_report(
        seeds=EVALUATION if args.stage == "evaluation" else DEVELOPMENT, output_dir=args.output_dir
    )
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(output, report["status_totals"], report["comparison"]["estimates"].get(PRIMARY))
    return 0 if report["comparison"]["included_pairs"] == len(report["pairs"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
