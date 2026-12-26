"""Natural paired games with and without declining to pay for an attack on oneself."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from sgs.simulation.assistance_evidence import declared_assistance_report, declared_metrics
from sgs.strategy.valuation import PublicResourceModel

from .response_pairs import ROOT, ResponseExperiment, run_study


def _aggregate(pairs: list[dict[str, Any]], arm: str) -> dict[str, Any]:
    rows = []
    for pair in pairs:
        game = pair[arm]
        if declared_metrics(game["windows"]) != game["metrics"]:
            raise ValueError("metrics disagree with observed payment windows")
        rows.extend(game["windows"])
    by: dict[str, dict[str, Counter[str]]] = {}
    for field in ("role", "general", "seat", "target_role", "target_general"):
        groups: dict[str, Counter[str]] = defaultdict(Counter)
        for row in rows:
            groups[str(row[field])].update(declared_metrics([row]))
        by[field] = dict(groups)
    return {"totals": declared_metrics(rows), "by": by}


def verify_pair(pair: dict[str, Any]) -> None:
    seq = pair["first_difference"]
    if not pair["included"] or seq is None:
        return
    rows = [
        next(row for row in pair[arm]["windows"] if row["locator"]["seq"] == seq)
        for arm in ("baseline", "planned")
    ]
    before, after = rows
    if (
        any(row["declared_target"] != row["player"] for row in rows)
        or before["player"] != after["player"]
        or before["beneficiary"] != after["beneficiary"]
        or not before["selected"]
        or after["selected"]
    ):
        raise ValueError("first difference outside a declared self-target refusal")


STUDY = ResponseExperiment(
    identifier="declared-assistance-v1",
    schema="sgs.declared-assistance-comparison/1",
    plan=ROOT / "experiments/plans/declared_assistance.md",
    roster=(
        "刘备",
        "诸葛亮",
        "关羽",
        "diy.user_design.guo_jia",
        "diy.user_design.cao_cao",
        "华佗",
        "diy.user_design.dong_zhuo",
        "大乔",
    ),
    development=tuple(range(1227901, 1227965)),
    evaluation=tuple(range(1228401, 1228465)),
    replay_seed=1227905,
    bootstrap_seed=1228398,
    resamples=10000,
    primary="paid_against_self",
    factor="avoid_funding_self_attack",
    check_first_window=True,
    model=lambda enabled: PublicResourceModel(avoid_funding_self_attack=enabled),
    observe=declared_assistance_report,
    aggregate=_aggregate,
    verify_pair=verify_pair,
)

if __name__ == "__main__":
    raise SystemExit(run_study(STUDY))
