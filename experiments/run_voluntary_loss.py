"""A one-seat active sequence ablation. The rules and other seven policies are fixed."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from sgs.strategy.valuation import PublicResourceModel

from .metrics.voluntary_loss import observe
from .response_pairs import ARMS, ROOT, ResponseExperiment, run_study


def _aggregate(pairs: list[dict[str, Any]], arm: str) -> dict[str, Any]:
    totals: Counter[str] = Counter()
    strata: dict[str, Counter[str]] = defaultdict(Counter)
    for pair in pairs:
        row = pair[arm]
        totals.update(row["metrics"])
        strata[row["role"]].update(row["metrics"])
        strata[row["role"]]["games"] += 1
    return {"totals": dict(totals), "by_role": strata}


def verify_pair(pair: dict[str, Any]) -> None:
    """Check the policy sidecar against rule evidence, not merely the reported scores."""
    if not pair["included"]:
        for arm in ARMS:
            item = pair[arm]
            if item["victory"] and item["status"] != "observed":
                raise ValueError(f"victory with unverified evidence: {item.get('reason')}")
        return
    seq = pair["first_difference"]
    if seq is not None and not any(
        w["locator"]["seq"] == seq and w["selected"] for arm in ARMS for w in pair[arm]["windows"]
    ):
        raise ValueError("first change did not select a study offer on either side")
    before, after = pair["baseline"], pair["planned"]
    if before["role"] != after["role"]:
        raise ValueError("different assigned roles in a controlled pair")
    if before["resource_scores"]:
        raise ValueError("unexpected pricing in the unpriced arm")
    priced = after["resource_scores"]
    windows = after["windows"]
    if len(priced) != len(windows) or any(
        (item["player"], item["decision_id"], item["handle"], item["selected"], item["health"])
        != (after["player"], w["locator"]["decision_id"], w["handle"], w["selected"], w["health"])
        for w, item in zip(windows, priced, strict=True)
    ):
        raise ValueError("unlinked resource estimate")


STUDY = ResponseExperiment(
    identifier="voluntary-loss-v1",
    schema="sgs.voluntary-loss-comparison/1",
    plan=ROOT / "experiments/plans/voluntary_loss.md",
    roster=(
        "diy.user_design.cao_cao",
        "diy.user_design.dong_zhuo",
        "diy.user_design.guo_jia",
        "黄盖",
        "关羽",
        "大乔",
        "司马懿",
        "华佗",
    ),
    development=tuple(range(1228001, 1228033)),
    evaluation=tuple(range(1228101, 1228165)),
    replay_seed=1228001,
    bootstrap_seed=1228099,
    resamples=10000,
    primary="critical_payments",
    factor="plan_active_resources",
    check_first_window=True,
    model=lambda enabled: PublicResourceModel(plan_active_resources=enabled),
    observe=observe,
    aggregate=_aggregate,
    switch_seat=4,
    verify_pair=verify_pair,
    telemetry_fields=("resource_scores",),
)

if __name__ == "__main__":
    raise SystemExit(run_study(STUDY))
