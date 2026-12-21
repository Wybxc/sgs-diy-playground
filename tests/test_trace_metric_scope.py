"""Semantic complexity metrics stay stable when a no-op listener is installed."""

from __future__ import annotations

from typing import Any

from sgs.rules.authoring import (
    DAMAGE_CAUSED,
    DAMAGE_CAUSED_AFTER,
    DAMAGE_RECEIVED,
    DAMAGE_SETTLED,
    DRAW_PHASE_BODY,
    DRAW_PHASE_START_SECOND,
    DYING_ENTER,
    PHASE_BEFORE_START,
    TURN_AFTER_START,
    TURN_BEFORE_END,
    BoundPlayer,
    General,
    Skill,
)
from sgs.rules.sdk import ContentBundle, ContentRegistry, ExtensionPackage, RuleBook
from sgs.simulation.production import DevelopmentConfig, run_development_game
from sgs.simulation.trace_report import (
    analyze_traces,
    render_trace_report_markdown,
    trace_scalar_metrics,
)


class _NoOpListener(General):
    """Installs listeners on selectively dispatched windows but changes nothing."""

    id = "test.trace_metric_scope.noop"
    name = "noop-listener"
    faction = "test"
    max_health = 4
    observe = Skill("observe", id="test.trace_metric_scope.observe")

    @observe.trigger(TURN_AFTER_START)
    async def turn_after_start(self: BoundPlayer, event: Any) -> None:
        del self, event

    @observe.trigger(TURN_BEFORE_END)
    async def turn_before_end(self: BoundPlayer, event: Any) -> None:
        del self, event

    @observe.trigger(DRAW_PHASE_START_SECOND)
    async def draw_second(self: BoundPlayer, event: Any) -> None:
        del self, event

    @observe.trigger(DRAW_PHASE_BODY)
    async def draw_body(self: BoundPlayer, event: Any) -> None:
        del self, event

    @observe.trigger(PHASE_BEFORE_START)
    async def phase_before(self: BoundPlayer, event: Any) -> None:
        del self, event

    @observe.trigger(DAMAGE_CAUSED)
    async def damage_caused(self: BoundPlayer, event: Any) -> None:
        del self, event

    @observe.trigger(DAMAGE_RECEIVED)
    async def damage_received(self: BoundPlayer, event: Any) -> None:
        del self, event

    @observe.trigger(DAMAGE_CAUSED_AFTER)
    async def damage_caused_after(self: BoundPlayer, event: Any) -> None:
        del self, event

    @observe.trigger(DAMAGE_SETTLED)
    async def damage_settled(self: BoundPlayer, event: Any) -> None:
        del self, event

    @observe.trigger(DYING_ENTER)
    async def dying_enter(self: BoundPlayer, event: Any) -> None:
        del self, event


def _bundle() -> ContentBundle:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.trace-metric-scope",
            version="1",
            generals=(_NoOpListener,),
        ),
        digest="c" * 64,
    )
    return registry.resolve()


def _decision_fact(record: Any) -> tuple[Any, ...]:
    selected = record.selected
    return (
        record.decision_id,
        record.player,
        record.context,
        record.source_skill,
        record.accepted,
        record.rejection_reason,
        None if selected is None else selected.kind,
        () if selected is None else tuple(item.handle for item in selected.items),
    )


def _resolution_fact(record: Any) -> tuple[Any, ...]:
    return (
        record.resolution_id,
        record.frame_kind,
        record.parent,
        record.action,
        record.outcome,
    )


def test_noop_listener_changes_recorded_events_but_not_rule_results_or_semantic_nodes(
    monkeypatch,
) -> None:
    content = _bundle()
    config = DevelopmentConfig(
        seed=7,
        game_id="trace-metric-scope",
        max_phases=200,
        max_actions=500,
        policy="uniform",
        generals=(_NoOpListener.name,) * 8,
    )
    with_listener = run_development_game(config, content=content)
    assert with_listener.status == "development-terminal"

    # Simulate a deployment in which the sparse observation windows are skipped
    # because no active grant is considered a listener. The initial state is
    # identical; only selective dispatch changes.
    monkeypatch.setattr(RuleBook, "has_granted_trigger", lambda self, timing, state: False)
    without_dispatch = run_development_game(config, content=content)
    assert without_dispatch.status == "development-terminal"

    assert with_listener.trace.initial_state == without_dispatch.trace.initial_state
    assert with_listener.trace.outcome == without_dispatch.trace.outcome
    assert with_listener.trace.final_state == without_dispatch.trace.final_state
    assert [_decision_fact(item) for item in with_listener.trace.decisions] == [
        _decision_fact(item) for item in without_dispatch.trace.decisions
    ]
    assert [_resolution_fact(item) for item in with_listener.trace.resolutions] == [
        _resolution_fact(item) for item in without_dispatch.trace.resolutions
    ]

    with_report = analyze_traces([with_listener.trace])
    without_report = analyze_traces([without_dispatch.trace])
    with_complexity = with_report["complexity"]["per_run"][0]
    without_complexity = without_report["complexity"]["per_run"][0]
    assert with_complexity["events"] > without_complexity["events"]
    assert with_complexity["invocations"] > without_complexity["invocations"]
    assert with_complexity["decisions"] == without_complexity["decisions"]
    assert with_complexity["resolution_nodes"] == without_complexity["resolution_nodes"]
    assert with_complexity["resolution_nodes"] > 0
    assert with_complexity["resolution_node_kinds"] == without_complexity["resolution_node_kinds"]
    assert "card_use" in with_complexity["resolution_node_kinds"]
    assert (
        trace_scalar_metrics(with_listener.trace)["complexity"]["resolution_nodes"]
        == trace_scalar_metrics(without_dispatch.trace)["complexity"]["resolution_nodes"]
    )

    scope = with_report["complexity"]["metric_scope"]
    assert "no-op trigger listener" in scope["semantic_execution"]["resolution_nodes"]
    assert (
        "only while a matching listener is installed" in scope["dispatch_and_interaction"]["events"]
    )
    markdown = render_trace_report_markdown(with_report)
    assert "不受仅观察/空监听技能影响" in markdown
    assert "稀疏时机仅在存在监听器时派发" in markdown
