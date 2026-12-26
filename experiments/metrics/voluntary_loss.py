"""A read-only analyst extension shared by sgs-dev analyze and the paired study."""

from __future__ import annotations

from functools import partial

from sgs.contracts.action import SelfResourceStep
from sgs.contracts.trace import TraceDocument
from sgs.simulation.resource_evidence import active_resource_report
from sgs.simulation.trace_report import MetricObservation, TraceLocator, TraceMetric

# Choose the seat, ability and sequence under study explicitly. Older files
# with no declared costs must not be interpreted as evidence of free draws.
observe = partial(
    active_resource_report,
    player=4,
    skill="standard.kurou",
    steps=(SelfResourceStep("lose_health", 1), SelfResourceStep("draw_cards", 2)),
)


def diagnostic(document: TraceDocument) -> MetricObservation:
    result = observe(document)
    if result["status"] != "observed":
        return MetricObservation(None, unavailable_reason=result["reason"])
    return MetricObservation(
        result,
        unit="activation_evidence",
        evidence=tuple(TraceLocator(**w["locator"]) for w in result["windows"]),
    )


SGS_METRICS = (
    TraceMetric(
        "voluntary_loss",
        "4 号苦肉的合法菜单、实际支付、濒死、救援、离场与摸牌证据",
        diagnostic,
    ),
)
