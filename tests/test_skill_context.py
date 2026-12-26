from __future__ import annotations

from typing import Any

import pytest

from sgs.contracts.ids import CardId, InvocationId, PlayerId, SkillId
from sgs.contracts.trace import (
    ChanceRecord,
    EventRecord,
    InvocationRecord,
    StateRecord,
)
from sgs.engine.state import Card, ZoneKind, ZoneRef
from sgs.rules.domain import (
    BoundPlayer,
    Damage,
    DamageEditor,
    DamageTiming,
    InvocationClosedError,
    ReadOnlySkillContext,
    RuleContext,
    RuleViolation,
    SkillContext,
)
from sgs.rules.sdk import (
    ContentBundle,
    ContentRegistry,
    ExtensionPackage,
    General,
    trigger,
)
from sgs.simulation import FixtureConfig, run_fixture_game
from sgs.strategy.policies import DemoPolicy
from tests.helpers import build_runtime, drive

P1 = PlayerId(1)
P2 = PlayerId(2)


def test_real_skill_trace_separates_opportunities_invocations_and_attribution() -> None:
    document = run_fixture_game(
        FixtureConfig(seed=7, game_id="invocation-attribution", generals=("孙权", "夏侯惇")),
        {P1: DemoPolicy(1), P2: DemoPolicy(2)},
    ).document
    invocations = document.invocations
    by_id: dict[InvocationId, dict[str, InvocationRecord]] = {}
    for record in invocations:
        assert isinstance(record, InvocationRecord) and record.kind == "invocation"
        assert record.owner in (P1, P2) and isinstance(record.instance, int)
        assert record.status not in by_id.setdefault(record.invocation_id, {})
        by_id[record.invocation_id][record.status] = record

    assert invocations and document.decisions
    assert {record.status for record in invocations} == {
        "opportunity",
        "committed",
        "started",
        "completed",
    }
    for stages in by_id.values():
        started = stages["started"]
        completed = stages["completed"]
        assert completed.seq > started.seq
        assert (completed.skill, completed.owner, completed.instance, completed.parent) == (
            started.skill,
            started.owner,
            started.instance,
            started.parent,
        )
        if "opportunity" in stages:
            opportunity = stages["opportunity"]
            assert opportunity.seq < started.seq
            assert opportunity.parent == started.parent
            assert opportunity.event_id == started.event_id
            assert str(opportunity.skill) in {"standard.ganglie", "standard.zhiheng"}
            if "committed" in stages:
                # Ganglie's accepted self.invoke explicitly commits after it
                # entered; it is not a forged pre-handler active commitment.
                assert started.skill == SkillId("standard.ganglie")
                assert started.seq < stages["committed"].seq < completed.seq
        else:
            # Active Zhiheng commits before entering its handler. Triggers only
            # commit when they explicitly call invoke/commit_skill.
            assert started.skill == SkillId("standard.zhiheng")
            committed = stages["committed"]
            assert started.skill == committed.skill
            assert (committed.owner, committed.instance, committed.parent) == (
                started.owner,
                started.instance,
                started.parent,
            )
            assert committed.seq < started.seq

    # Qualified Ganglie opportunities belong only to the actual damage target.
    # In particular the damage Ganglie itself deals back to its source must not
    # fabricate a nested opportunity for the skill owner. Genuine nested skill
    # attribution is exercised separately by NestedProbe below.
    ganglie = [
        stages
        for stages in by_id.values()
        if stages["started"].skill == SkillId("standard.ganglie")
    ]
    assert ganglie
    events_by_id = {
        record.id: record for record in document.records if isinstance(record, EventRecord)
    }
    for stages in ganglie:
        opportunity = stages["opportunity"]
        damage = events_by_id[opportunity.event_id] if opportunity.event_id is not None else None
        assert damage is not None and damage.timing == "damage.after"
        assert damage.payload["target"] == int(opportunity.owner)
        assert stages["started"].parent is None
    assert any(
        started.skill == SkillId("standard.zhiheng") and started.parent is None
        for started in (stages["started"] for stages in by_id.values())
    )

    attributed_decisions = [
        record for record in document.decisions if record.invocation_id is not None
    ]
    assert attributed_decisions
    for decision in attributed_decisions:
        assert decision.invocation_id is not None
        stages = by_id[decision.invocation_id]
        started = stages["started"]
        assert decision.source_skill == started.skill
        assert started.seq < decision.seq < stages["completed"].seq
    for evidence in (EventRecord, StateRecord, ChanceRecord):
        attributed = [
            record
            for record in document.records
            if isinstance(record, evidence) and record.invocation_id is not None
        ]
        assert attributed, evidence.__name__
        for record in attributed:
            invocation_id = record.invocation_id
            assert invocation_id is not None and invocation_id in by_id
            stages = by_id[invocation_id]
            assert stages["started"].seq < record.seq < stages["completed"].seq


def _bundle(*classes: type[General]) -> ContentBundle:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(name="test.skill-context", version="1", generals=classes),
        digest="c" * 64,
    )
    return registry.resolve()


def test_skill_context_identity_nested_attribution_and_closing() -> None:
    skill = SkillId("test.context.nested_probe")
    captured: list[SkillContext] = []
    pending_actions: list[Any] = []

    class NestedProbe(General):
        id = "test.context.nested_probe.general"
        name = "nested-probe"
        faction = "test"
        max_health = 4

        @trigger(skill, "nested probe", DamageTiming.AFTER)
        async def probe(self: BoundPlayer, event: Damage) -> None:
            ctx = self._context
            assert isinstance(ctx, SkillContext)
            assert ctx.owner == P2 and ctx.skill == skill and ctx.instance == 1
            assert ctx.invocation == ctx._engine.current_invocation_id
            assert ctx.open
            captured.append(ctx)
            if event.target != ctx.owner or event.source is None:
                # Entered for a nested event caused by this skill, but no effect.
                return
            await self.commit_skill()
            if ctx.counter(P2, ctx.instance, "nested") == 0:
                await ctx.set_counter(P2, ctx.instance, "nested", 1)
                action = ctx.damage(ctx.owner, P1, 1)
                assert action.bound and action.available()
                assert action.describe().kind == "deal_damage"
                assert action.describe().get("source_skill") == str(skill)
                pending_actions.append(action)
                inner = await action
                assert inner.dealt == 1 and inner.hp_after_application == 3
                # Entering the child did not replace or close the parent's binding.
                assert ctx.open and ctx._engine.current_invocation_id == ctx.invocation

    class Other(General):
        id = "test.context.other"
        name = "context-other"
        faction = "test"
        max_health = 4

    runtime, _rules, recorder = build_runtime(
        generals=("context-other", "nested-probe"), bundle=_bundle(NestedProbe, Other)
    )
    outcome = drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 1))
    assert outcome.dealt == 1
    assert runtime.state.players[P2].health == 3
    assert runtime.state.players[P1].health == 3
    assert len(captured) == 2
    outer, inner = captured
    assert outer.invocation != inner.invocation
    assert not outer.open and not inner.open
    # Bound metadata remains inspectable after closing, but operations are rejected.
    assert (outer.owner, outer.skill, outer.instance) == (P2, skill, 1)

    invocations = [record for record in recorder.ordered() if isinstance(record, InvocationRecord)]
    assert [
        (record.invocation_id, record.status, record.parent, record.event_id)
        for record in invocations
    ] == [
        (InvocationId(1), "opportunity", None, invocations[0].event_id),
        (InvocationId(1), "started", None, invocations[0].event_id),
        (InvocationId(1), "committed", None, invocations[0].event_id),
        (InvocationId(2), "opportunity", InvocationId(1), invocations[3].event_id),
        (InvocationId(2), "started", InvocationId(1), invocations[3].event_id),
        (InvocationId(2), "completed", InvocationId(1), invocations[3].event_id),
        (InvocationId(1), "completed", None, invocations[0].event_id),
    ]
    assert all(record.owner == P2 and record.skill == skill for record in invocations)
    assert [event.seq for event in invocations] == sorted(event.seq for event in invocations)

    events = [record for record in recorder.ordered() if isinstance(record, EventRecord)]
    # Nested damage windows are recorded while the outer invocation is still
    # active; the root damage windows finish after it unwinds and are unattributed.
    assert len(events) == 6
    health_events = [event for event in events if event.timing == "health.changed"]
    assert len(health_events) == 2
    assert any(
        event.targets == (P1,)
        and event.source_skill == skill
        and event.invocation_id == InvocationId(1)
        for event in health_events
    )
    nested_before = next(
        event for event in events if event.timing == "damage.before" and event.targets == (P1,)
    )
    nested_after = next(
        event for event in events if event.timing == "damage.after" and event.targets == (P1,)
    )
    assert nested_before.source_skill == skill and nested_before.invocation_id == InvocationId(1)
    assert nested_after.source_skill == skill and nested_after.invocation_id == InvocationId(1)
    assert nested_after.payload["health_after"] == 3
    attributed_state = [
        record
        for record in recorder.records
        if isinstance(record, StateRecord) and record.invocation_id == InvocationId(1)
    ]
    assert {record.reason for record in attributed_state} >= {"set counter nested", "受到伤害"}

    recorded = len(recorder.records)
    snapshot = runtime.state.snapshot()
    with pytest.raises(InvocationClosedError, match="has ended"):
        outer.set_counter(P2, 1, "late", 1)
    with pytest.raises(InvocationClosedError, match="has ended"):
        outer.damage(P2, P1, 1)
    with pytest.raises(InvocationClosedError, match="has ended"):
        drive(runtime, pending_actions[0].execute())
    for query in (
        lambda: outer.hand(P1),
        lambda: outer.general_cards(P1),
        lambda: outer.card_uses,
        lambda: outer.resolutions,
    ):
        with pytest.raises(InvocationClosedError, match="has ended"):
            query()
    assert runtime.state.snapshot() == snapshot
    assert len(recorder.records) == recorded


def test_failed_handler_records_failure_and_keeps_scope_closed() -> None:
    skill = SkillId("test.context.failing_probe")
    captured: list[SkillContext] = []

    class FailingProbe(General):
        id = "test.context.failing_probe.general"
        name = "failing-probe"
        faction = "test"
        max_health = 4

        @trigger(skill, "failing probe", DamageTiming.BEFORE)
        async def fail(self: BoundPlayer, event: Any) -> None:
            ctx = self._context
            assert isinstance(ctx, SkillContext)
            assert isinstance(event, DamageEditor) and event.open
            captured.append(ctx)
            raise LookupError("probe handler failed")

    class Other(General):
        id = "test.context.failing_other"
        name = "failing-other"
        faction = "test"
        max_health = 4

    runtime, _rules, recorder = build_runtime(
        generals=("failing-probe", "failing-other"), bundle=_bundle(FailingProbe, Other)
    )
    with pytest.raises(LookupError, match="probe handler failed"):
        drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 1))
    ordered = recorder.ordered()
    failed_events = [record for record in ordered if isinstance(record, EventRecord)]
    assert len(failed_events) == 1
    failed_event = failed_events[0]
    assert failed_event.timing == DamageTiming.BEFORE and failed_event.status == "failed"
    assert failed_event.invocation_id is None and failed_event.payload["amount"] == 1
    invocations = [record for record in ordered if isinstance(record, InvocationRecord)]
    assert [record.status for record in invocations] == ["opportunity", "started", "failed"]
    assert {record.invocation_id for record in invocations} == {InvocationId(1)}
    assert len(captured) == 1 and not captured[0].open
    with pytest.raises(InvocationClosedError):
        captured[0].set_counter(P2, 1, "late", 1)
    assert runtime.state.players[P2].health == 4


def test_active_and_read_only_query_bindings_share_identical_pure_queries() -> None:
    runtime, _rules, recorder = build_runtime(
        generals=("关羽", "张飞"),
        cards=(
            Card(CardId(1), "杀", "spade", 7),
            Card(CardId(2), "闪", "heart", 2),
            Card(CardId(3), "桃", "heart", 3),
        ),
        hands={1: (1,)},
    )
    state = runtime.state
    state.move_cards((CardId(2),), ZoneRef(ZoneKind.EQUIPMENT, P1))
    state.move_cards((CardId(3),), ZoneRef(ZoneKind.JUDGE, P1))
    runtime.set_phase_context(1, P1, "play")
    skill = SkillId("test.context.shared-query-probe")
    instance = runtime.grant_skill(P1, skill)
    runtime.set_counter(P1, instance, "markers", 3)

    read_context = RuleContext.wrap(runtime)
    read_only = ReadOnlySkillContext(
        state,
        owner=P1,
        skill=skill,
        instance=instance,
        runtime=runtime,
    )
    before = (state.snapshot(), len(recorder.records))
    checks = (
        lambda ctx: ctx.current_player,
        lambda ctx: ctx.current_phase,
        lambda ctx: ctx.turn_number,
        lambda ctx: ctx.phase_instance,
        lambda ctx: ctx.is_alive(P1),
        lambda ctx: ctx.health(P1),
        lambda ctx: ctx.max_health(P1),
        lambda ctx: ctx.player_name(P1),
        lambda ctx: ctx.gender(P1),
        lambda ctx: ctx.faction(P1),
        lambda ctx: ctx.player_ids(),
        lambda ctx: ctx.is_current_player(P1),
        lambda ctx: ctx.has_skill(P1, skill),
        lambda ctx: ctx.has_skill_definition(skill),
        lambda ctx: ctx.is_play_phase(P1),
        lambda ctx: ctx.queries.distance(P1, P2),
        lambda ctx: ctx.in_attack_range(P1, P2),
        lambda ctx: ctx.use_limit(P1, "杀"),
        lambda ctx: ctx.per_name_use_limit(P1),
        lambda ctx: ctx.can_target(P1, P2, "杀"),
        lambda ctx: ctx.used_in_phase(P1, "杀"),
        lambda ctx: ctx.hand(P1),
        lambda ctx: ctx.equipment(P1),
        lambda ctx: ctx.judge_zone(P1),
        lambda ctx: ctx.general_cards(P1),
        lambda ctx: ctx.card(CardId(1)),
        lambda ctx: ctx.describe_card(CardId(1)),
        lambda ctx: ctx.counter(P1, instance, "markers"),
    )
    assert [check(read_only) for check in checks] == [check(read_context) for check in checks]
    assert (state.snapshot(), len(recorder.records)) == before

    # Without a live runtime, only truly static state queries remain available.
    state_only = ReadOnlySkillContext(
        state,
        owner=P1,
        skill=skill,
        instance=instance,
    )
    assert state_only.health(P1) == read_context.health(P1)
    assert state_only.has_skill_definition(skill) is False
    for read in (
        lambda: state_only.phase_instance,
        lambda: state_only.queries,
        lambda: state_only.used_in_phase(P1, "杀"),
    ):
        with pytest.raises(RuleViolation, match="runtime-backed"):
            read()

    # Ending the concrete grant immediately closes every read-only query.
    runtime.revoke_skill(P1, instance, reason="测试：关闭查询绑定")
    for check in checks:
        with pytest.raises(InvocationClosedError):
            check(read_only)
    assert read_context.health(P1) == runtime.state.players[P1].health
