"""Paired natural games for the predeclared consecutive-response resource check."""

from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from sgs.simulation.response_evidence import response_payment_report
from sgs.strategy.valuation import PublicResourceModel

from .response_pairs import (
    NAMES,
    ROOT,
    ResponseExperiment,
    paired_comparison,
    paired_report,
    run_study,
)

PLAN = ROOT / "experiments/plans/consecutive_responses.md"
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


STUDY = ResponseExperiment(
    identifier="consecutive-responses-v1",
    schema="sgs.consecutive-response-comparison/1",
    plan=PLAN,
    roster=ROSTER,
    development=DEVELOPMENT,
    evaluation=EVALUATION,
    replay_seed=1227032,
    bootstrap_seed=1227199,
    primary="partial_then_loss",
    factor="plan_consecutive_responses",
    check_first_window=False,
    model=lambda enabled: PublicResourceModel(plan_consecutive_responses=enabled),
    observe=response_payment_report,
    aggregate=_aggregate,
)


def _compare(pairs: list[dict[str, Any]]) -> dict[str, Any]:
    return paired_comparison(STUDY, pairs)


def build_report(*, seeds: tuple[int, ...], output_dir: Path) -> dict[str, Any]:
    return paired_report(STUDY, seeds=seeds, output_dir=output_dir)


def main() -> int:
    return run_study(STUDY)


if __name__ == "__main__":
    raise SystemExit(main())
