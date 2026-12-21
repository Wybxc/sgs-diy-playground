"""Independent production evidence for dying-flow windows and nested insertion.

Source expectations: bahamut-2018.3-16 sn=118 N/O and sn=121. The dying flow
distinguishes entering dying, after entering dying, repeated still-dying
windows and the post-settlement timing after rescue or the finished death
flow. Damage and lose-health deductions insert dying before the enclosing
flow resumes, and a nested dying flow completes before its caller resumes.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from sgs.contracts.choice import ChoiceView, Selection
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.authoring import (
    DYING_AFTER_ENTER,
    DYING_ENTER,
    DYING_RESPONSE,
    DYING_SETTLED,
    BoundPlayer,
    General,
    Skill,
    TriggerActivation,
)
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import (
    P1,
    P2,
    P3,
    P4,
)
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime

PEACH = "桃"
OBSERVER_SKILL = SkillId("test.s0-dying-flow/observer")
ENTRY_RESCUE_SKILL = SkillId("test.s0-dying-flow/entry-rescue")
RESPONSE_RESCUE_SKILL = SkillId("test.s0-dying-flow/response-rescue")
NESTED_SKILL = SkillId("test.s0-dying-flow/nested")


@dataclass(frozen=True, slots=True)
class DyingWindowObservation:
    timing: str
    target: int
    health: int
    window: int | None
    start: int | None
    died: bool | None


_OBSERVED: list[DyingWindowObservation] = []


def _observe(event: Any) -> None:
    payload = event.payload
    _OBSERVED.append(
        DyingWindowObservation(
            timing=str(event.timing),
            target=int(payload["target"]),
            health=int(payload["health"]),
            window=None if "window" not in payload else int(payload["window"]),
            start=None if "start" not in payload else int(payload["start"]),
            died=None if "died" not in payload else bool(payload["died"]),
        )
    )


class DyingObserver(General):
    id = "test.s0-dying-flow.observer"
    name = "dying-flow-observer"
    faction = "test"
    max_health = 4

    observer = Skill("濒死窗口探针", id=OBSERVER_SKILL)

    @observer.trigger(DYING_ENTER, activation=TriggerActivation.MANDATORY)
    async def on_enter(self: BoundPlayer, event: Any) -> None:
        del self
        _observe(event)

    @observer.trigger(DYING_AFTER_ENTER, activation=TriggerActivation.MANDATORY)
    async def on_after_enter(self: BoundPlayer, event: Any) -> None:
        del self
        _observe(event)

    @observer.trigger(DYING_RESPONSE, activation=TriggerActivation.MANDATORY)
    async def on_response(self: BoundPlayer, event: Any) -> None:
        del self
        _observe(event)

    @observer.trigger(DYING_SETTLED, activation=TriggerActivation.MANDATORY)
    async def on_settled(self: BoundPlayer, event: Any) -> None:
        del self
        _observe(event)


class DyingEntryRescue(General):
    id = "test.s0-dying-flow.entry-rescue"
    name = "dying-entry-rescue"
    faction = "test"
    max_health = 4

    entry = Skill("濒死入口回复", id=ENTRY_RESCUE_SKILL)

    @entry.trigger(
        DYING_ENTER.where(lambda _owner, event: int(event.payload.get("target", 0)) == int(P2)),
        activation=TriggerActivation.MANDATORY,
    )
    async def rescue_on_entry(self: BoundPlayer, event: Any) -> None:
        target = self.player(PlayerId(int(event.payload["target"])))
        await self.recover(target, 1, message="测试：进入濒死时回复体力")


class NestedDyingDamage(General):
    id = "test.s0-dying-flow.nested"
    name = "dying-flow-nested"
    faction = "test"
    max_health = 4

    nested = Skill("濒死嵌套伤害", id=NESTED_SKILL)

    @nested.trigger(
        DYING_ENTER.where(lambda _owner, event: int(event.payload.get("target", 0)) == int(P2)),
        activation=TriggerActivation.MANDATORY,
    )
    async def hurt_self(self: BoundPlayer, event: Any) -> None:
        del event
        await self.damage(self, 4)


class DyingResponseRescue(General):
    id = "test.s0-dying-flow.response-rescue"
    name = "dying-response-rescue"
    faction = "test"
    max_health = 4

    response = Skill("濒死时回复", id=RESPONSE_RESCUE_SKILL)

    @response.trigger(
        DYING_RESPONSE.where(
            lambda _owner, event: (
                int(event.payload.get("target", 0)) == int(P2)
                and int(event.payload.get("window", 0)) == 1
            )
        ),
        activation=TriggerActivation.MANDATORY,
    )
    async def rescue_in_window(self: BoundPlayer, event: Any) -> None:
        target = self.player(PlayerId(int(event.payload["target"])))
        await self.recover(target, 1, message="测试：处于濒死状态时回复体力")


def _book(*generals: type[General]) -> RuleBook:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-dying-flow",
            version="1",
            generals=generals,
        ),
        digest="5" * 64,
    )
    return RuleBook(registry.resolve())


def _expected(
    rows: tuple[tuple[str, int, int, int | None, int | None, bool | None], ...],
) -> tuple[DyingWindowObservation, ...]:
    return tuple(DyingWindowObservation(*row) for row in rows)


def _flow_violations(
    observed: tuple[DyingWindowObservation, ...],
    expected: tuple[DyingWindowObservation, ...],
) -> set[str]:
    return set() if observed == expected else {"DW1"}


def _events(recorder: Any) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


def _event_seq(recorder: Any, timing: str, target: PlayerId) -> int:
    matches = [
        event
        for event in _events(recorder)
        if event.timing == timing and event.payload.get("target") == int(target)
    ]
    assert len(matches) == 1, (timing, target, matches)
    return int(matches[0].seq)


def test_entry_rescue_ends_dying_before_after_entry_or_card_rescue_windows() -> None:
    _OBSERVED.clear()
    runtime, rules, recorder, _ids = _basic_runtime(
        {},
        seats=(1, 2, 3, 4),
        triggers=_book(DyingObserver, DyingEntryRescue),
    )
    state = runtime.state
    runtime.grant_skill(P1, OBSERVER_SKILL)
    runtime.grant_skill(P3, ENTRY_RESCUE_SKILL)
    state.players[P2].health = 1
    enter_play(runtime, P1, 1)

    outcome = drive(runtime, rules.context.resolve_damage(P1, P2, 1))

    assert outcome.dying is not None
    assert outcome.dying.rescued and outcome.dying.health_after == 1
    assert state.players[P2].alive
    assert not [record for record in recorder.records if isinstance(record, DecisionRecord)]
    expected = _expected(
        (
            ("dying.enter", int(P2), 0, None, None, None),
            ("dying.settled", int(P2), 1, None, None, False),
        )
    )
    observed = tuple(_OBSERVED)
    assert _flow_violations(observed, expected) == set()
    assert _flow_violations(
        observed[:1] + _expected((("dying.after_enter", int(P2), 0, None, None, None),)),
        expected,
    ) == {"DW1"}
    assert _event_seq(recorder, "dying.settled", P2) < _event_seq(recorder, "damage.after", P2)
    assert state.invariant_violations() == []


def test_restarted_rescue_windows_emit_source_ordered_response_timings() -> None:
    _OBSERVED.clear()

    def decline(
        _observation: Observation,
        _request: DecisionRequest,
        _choice: ChoiceView,
    ) -> Selection:
        return Selection("none")

    runtime, rules, recorder, ids = _basic_runtime(
        {1: (PEACH,), 3: (PEACH,), 4: (PEACH,)},
        seats=(1, 2, 3, 4),
        policies={P1: ScriptedPolicy(decline)},
        triggers=_book(DyingObserver),
    )
    state = runtime.state
    runtime.grant_skill(P1, OBSERVER_SKILL)
    state.players[P2].health = -1
    enter_play(runtime, P1, 1)

    outcome = drive(runtime, rules.context.resolve_dying(P2, P1))

    assert outcome.rescued and outcome.health_after == 1
    assert len(outcome.rescues) == 2
    assert [(rescue.rescuer, rescue.card) for rescue in outcome.rescues] == [
        (P3, ids[3][0]),
        (P4, ids[4][0]),
    ]
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert [record.player for record in decisions] == [P1, P3, P4]
    assert [
        record.selected.kind if record.selected is not None else None for record in decisions
    ] == ["none", "some", "some"]
    expected = _expected(
        (
            ("dying.enter", int(P2), -1, None, None, None),
            ("dying.after_enter", int(P2), -1, None, None, None),
            ("dying.response", int(P2), -1, 1, int(P1), None),
            ("dying.response", int(P2), 0, 2, int(P3), None),
            ("dying.settled", int(P2), 1, None, None, False),
        )
    )
    observed = tuple(_OBSERVED)
    assert _flow_violations(observed, expected) == set()
    wrapped = replace(observed[3], start=int(P1))
    assert _flow_violations((*observed[:3], wrapped, *observed[4:]), expected) == {"DW1"}
    assert _flow_violations(
        tuple(
            item for item in observed if item.timing not in {"dying.after_enter", "dying.response"}
        ),
        expected,
    ) == {"DW1"}
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == tuple(
        rescue.card for rescue in outcome.rescues
    )
    assert state.invariant_violations() == []


def test_still_dying_window_skill_can_end_dying_before_card_responses() -> None:
    _OBSERVED.clear()
    runtime, rules, recorder, _ids = _basic_runtime(
        {},
        seats=(1, 2, 3, 4),
        triggers=_book(DyingObserver, DyingResponseRescue),
    )
    state = runtime.state
    runtime.grant_skill(P1, OBSERVER_SKILL)
    runtime.grant_skill(P3, RESPONSE_RESCUE_SKILL)
    state.players[P2].health = 0
    enter_play(runtime, P1, 1)

    outcome = drive(runtime, rules.context.resolve_dying(P2, P1))

    assert outcome.rescued and outcome.health_after == 1
    assert outcome.rescues == ()
    assert not [record for record in recorder.records if isinstance(record, DecisionRecord)]
    expected = _expected(
        (
            ("dying.enter", int(P2), 0, None, None, None),
            ("dying.after_enter", int(P2), 0, None, None, None),
            ("dying.response", int(P2), 0, 1, int(P1), None),
            ("dying.settled", int(P2), 1, None, None, False),
        )
    )
    assert _flow_violations(tuple(_OBSERVED), expected) == set()
    assert state.invariant_violations() == []


def test_failed_rescue_runs_death_flow_before_dying_settled_timing() -> None:
    _OBSERVED.clear()
    runtime, rules, recorder, _ids = _basic_runtime(
        {},
        seats=(1, 2, 3, 4),
        triggers=_book(DyingObserver),
    )
    state = runtime.state
    runtime.grant_skill(P1, OBSERVER_SKILL)
    state.players[P2].health = 0
    enter_play(runtime, P1, 1)

    outcome = drive(runtime, rules.context.resolve_dying(P2, P1))

    assert outcome.died and not outcome.rescued and outcome.health_after == 0
    assert not state.players[P2].alive
    assert not [record for record in recorder.records if isinstance(record, DecisionRecord)]
    expected = _expected(
        (
            ("dying.enter", int(P2), 0, None, None, None),
            ("dying.after_enter", int(P2), 0, None, None, None),
            ("dying.response", int(P2), 0, 1, int(P1), None),
            ("dying.settled", int(P2), 0, None, None, True),
        )
    )
    assert _flow_violations(tuple(_OBSERVED), expected) == set()
    assert (
        _event_seq(recorder, "dying.response", P2)
        < _event_seq(recorder, "death.time", P2)
        < _event_seq(recorder, "death.before_leave", P2)
        < _event_seq(recorder, "death", P2)
        < _event_seq(recorder, "dying.settled", P2)
    )
    assert state.invariant_violations() == []


def test_nested_dying_completes_before_outer_dying_window_resumes() -> None:
    _OBSERVED.clear()
    runtime, rules, recorder, ids = _basic_runtime(
        {1: (PEACH, PEACH)},
        seats=(1, 2, 3, 4),
        triggers=_book(DyingObserver, NestedDyingDamage),
    )
    state = runtime.state
    runtime.grant_skill(P1, OBSERVER_SKILL)
    runtime.grant_skill(P3, NESTED_SKILL)
    state.players[P2].health = 2
    enter_play(runtime, P1, 1)

    outcome = drive(runtime, rules.context.resolve_damage(P1, P2, 2))

    assert outcome.dying is not None and outcome.dying.rescued
    assert state.players[P2].health == 1 and state.players[P3].health == 1
    assert state.players[P2].alive and state.players[P3].alive
    assert state.hand(P1) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == tuple(ids[1])
    expected = _expected(
        (
            ("dying.enter", int(P2), 0, None, None, None),
            ("dying.enter", int(P3), 0, None, None, None),
            ("dying.after_enter", int(P3), 0, None, None, None),
            ("dying.response", int(P3), 0, 1, int(P1), None),
            ("dying.settled", int(P3), 1, None, None, False),
            ("dying.after_enter", int(P2), 0, None, None, None),
            ("dying.response", int(P2), 0, 1, int(P1), None),
            ("dying.settled", int(P2), 1, None, None, False),
        )
    )
    observed = tuple(_OBSERVED)
    assert _flow_violations(observed, expected) == set()
    assert _flow_violations(
        observed[:4] + observed[5:6] + observed[4:5] + observed[6:],
        expected,
    ) == {"DW1"}
    assert (
        _event_seq(recorder, "dying.settled", P3)
        < _event_seq(recorder, "damage.after", P3)
        < _event_seq(recorder, "dying.after_enter", P2)
        < _event_seq(recorder, "dying.settled", P2)
        < _event_seq(recorder, "damage.after", P2)
    )
    committed = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == NESTED_SKILL
    ]
    assert [record.status for record in committed] == [
        "opportunity",
        "started",
        "committed",
        "completed",
    ]
    assert state.invariant_violations() == []
