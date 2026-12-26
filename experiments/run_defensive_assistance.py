"""Paired natural games for the predeclared defensive assistance contrast."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from sgs.simulation.assistance_evidence import assistance_metrics, defensive_assistance_report
from sgs.strategy.valuation import PublicResourceModel

from .response_pairs import ROOT, ResponseExperiment, run_study


def _aggregate(pairs: list[dict[str, Any]], arm: str) -> dict[str, Any]:
    totals: Counter[str] = Counter()
    strata: dict[str, dict[str, Counter[str]]] = {
        field: defaultdict(Counter)
        for field in (
            "role",
            "general",
            "seat",
            "purpose",
            "beneficiary_role",
            "source_player",
            "skill",
        )
    }
    for pair in pairs:
        game = pair[arm]
        totals.update(game["metrics"])
        if assistance_metrics(game["windows"]) != game["metrics"]:
            raise ValueError("window evidence disagrees with game metrics")
        for row in game["windows"]:
            metrics = assistance_metrics([row])
            for field, groups in strata.items():
                groups[str(row[field])].update(metrics)
    return {"totals": dict(totals), "by": strata}


STUDY = ResponseExperiment(
    identifier="defensive-assistance-v1",
    schema="sgs.defensive-assistance-comparison/1",
    plan=ROOT / "experiments/plans/defensive_assistance.md",
    roster=(
        "standard.cao_cao",
        "diy.user_design.guo_jia",
        "吕布",
        "司马懿",
        "甄姬",
        "diy.user_design.dong_zhuo",
        "华佗",
        "大乔",
    ),
    development=tuple(range(1227633, 1227657)),
    evaluation=tuple(range(1227800, 1227864)),
    replay_seed=1227634,
    bootstrap_seed=1227799,
    primary="rebel_to_lord",
    factor="plan_defensive_assistance",
    check_first_window=True,
    model=lambda enabled: PublicResourceModel(plan_defensive_assistance=enabled),
    observe=defensive_assistance_report,
    aggregate=_aggregate,
)

if __name__ == "__main__":
    raise SystemExit(run_study(STUDY))
