"""Per-event repeated trigger opportunities share one deterministic lifecycle."""

from __future__ import annotations

from typing import Any, cast

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import EventId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import InvocationRecord
from sgs.engine.events import GameEvent
from sgs.rules.authoring import BoundPlayer, EventPattern, General, OncePerTurn, Skill
from sgs.rules.sdk import ContentRegistry, ExtensionPackage
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, build_runtime, drive

P1 = PlayerId(1)
TIMING = "test.trigger_repetition/event"
REPEAT_SKILL = SkillId("test.trigger_repetition.repeat")
LIMITED_SKILL = SkillId("test.trigger_repetition.limited")


def _decode(event: GameEvent) -> GameEvent:
    return event


REPEAT_PATTERN = EventPattern(TIMING, _decode).up_to(
    lambda _owner, event: int(event.payload.get("count", 0))
)


class _Repeater(General):
    id = "test.trigger_repetition.repeater"
    name = "repeater"
    faction = "test"
    max_health = 4

    repeat = Skill("repeat", id=REPEAT_SKILL)

    @repeat.trigger(REPEAT_PATTERN)
    async def on_event(self: BoundPlayer, event: GameEvent) -> None:
        del event
        if await self.invoke(
            "repeat?",
            accept_label="yes",
            decline_label="no",
            key="activate",
        ):
            CALLS.append(int(self.id))


class _LimitedRepeater(General):
    id = "test.trigger_repetition.limited"
    name = "limited-repeater"
    faction = "test"
    max_health = 4

    limited = Skill("limited-repeat", id=LIMITED_SKILL)

    @limited.trigger(REPEAT_PATTERN, limit=OncePerTurn())
    async def on_event(self: BoundPlayer, event: GameEvent) -> None:
        del event
        if await self.invoke(
            "repeat?",
            accept_label="yes",
            decline_label="no",
            key="activate",
        ):
            CALLS.append(int(self.id))


class _Bystander(General):
    id = "test.trigger_repetition.bystander"
    name = "bystander"
    faction = "test"
    max_health = 4


CALLS: list[int] = []


def _bundle(*classes: type[General]) -> Any:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.trigger-repetition",
            version="1",
            generals=classes,
        ),
        digest="a" * 64,
    )
    return registry.resolve()


class _AcceptFirstN:
    def __init__(self, accepts: int) -> None:
        self.accepts = accepts
        self.asked = 0

    def __call__(
        self, _observation: Observation, _request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert [option.label for option in view.options] == ["yes", "no"]
        accept = self.asked < self.accepts
        self.asked += 1
        return pick(view.options[0 if accept else 1].handle)


def _runtime(general: type[General], policy: _AcceptFirstN) -> tuple[Any, MemoryRecorder]:
    runtime, _rules, recorder = build_runtime(
        generals=("repeater", "bystander")
        if general is _Repeater
        else ("limited-repeater", "bystander"),
        bundle=_bundle(general, _Bystander),
        policies={
            P1: ScriptedPolicy(policy),
            PlayerId(2): ScriptedPolicy(policy),
        },
    )
    return runtime, recorder


def _invocations(recorder: Any, skill: SkillId) -> list[InvocationRecord]:
    return [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == skill
    ]


def test_repeated_trigger_caps_within_event_and_resets_for_next_event() -> None:
    CALLS.clear()
    policy = _AcceptFirstN(100)
    runtime, recorder = _runtime(_Repeater, policy)

    drive(
        runtime,
        runtime.dispatch(
            TIMING,
            actor=P1,
            targets=(),
            payload={"count": 2, "eligible": True},
            summary="two activations",
        ),
    )
    assert len(CALLS) == 2
    invocations = _invocations(recorder, REPEAT_SKILL)
    assert [record.status for record in invocations] == [
        "opportunity",
        "started",
        "committed",
        "completed",
        "opportunity",
        "started",
        "committed",
        "completed",
    ]

    drive(
        runtime,
        runtime.dispatch(
            TIMING,
            actor=P1,
            targets=(),
            payload={"count": 2, "eligible": True},
            summary="new event resets cap",
        ),
    )
    assert len(CALLS) == 4
    assert len(_invocations(recorder, REPEAT_SKILL)) == 16

    drive(
        runtime,
        runtime.dispatch(
            TIMING,
            actor=P1,
            targets=(),
            payload={"count": 0, "eligible": True},
            summary="zero activation limit suppresses opportunity",
        ),
    )
    assert len(CALLS) == 4
    assert len(_invocations(recorder, REPEAT_SKILL)) == 16


def test_repeated_trigger_stops_after_decline_and_does_not_reprompt() -> None:
    CALLS.clear()
    runtime, recorder = _runtime(_Repeater, _AcceptFirstN(1))

    drive(
        runtime,
        runtime.dispatch(
            TIMING,
            actor=P1,
            targets=(),
            payload={"count": 3, "eligible": True},
            summary="accept then decline",
        ),
    )

    assert len(CALLS) == 1 and CALLS[0] == int(P1)
    assert [record.status for record in _invocations(recorder, REPEAT_SKILL)] == [
        "opportunity",
        "started",
        "committed",
        "completed",
        "opportunity",
        "started",
        "declined",
        "completed",
    ]

    CALLS.clear()
    runtime, recorder = _runtime(_Repeater, _AcceptFirstN(0))
    drive(
        runtime,
        runtime.dispatch(
            TIMING,
            actor=P1,
            targets=(),
            payload={"count": 3, "eligible": True},
            summary="decline immediately",
        ),
    )
    assert CALLS == []
    assert [record.status for record in _invocations(recorder, REPEAT_SKILL)] == [
        "opportunity",
        "started",
        "declined",
        "completed",
    ]


def test_repeated_trigger_still_obeys_declared_usage_limit() -> None:
    CALLS.clear()
    runtime, recorder = _runtime(_LimitedRepeater, _AcceptFirstN(100))

    drive(
        runtime,
        runtime.dispatch(
            TIMING,
            actor=P1,
            targets=(),
            payload={"count": 2, "eligible": True},
            summary="usage limit outranks repeat limit",
        ),
    )

    assert len(CALLS) == 1
    assert [record.status for record in _invocations(recorder, LIMITED_SKILL)] == [
        "opportunity",
        "started",
        "committed",
        "completed",
    ]


def test_event_pattern_up_to_validates_and_composes_with_where() -> None:
    with pytest.raises(ValueError, match="callable activation limit"):
        REPEAT_PATTERN.up_to(cast(Any, None))

    filtered = REPEAT_PATTERN.where(lambda _owner, event: bool(event.payload.get("eligible")))
    runtime, recorder = _runtime(_Repeater, _AcceptFirstN(100))
    state = runtime.state
    event_ineligible = GameEvent(
        id=EventId(1),
        timing=TIMING,
        parent=None,
        actor=P1,
        targets=(),
        source_card=None,
        source_skill=None,
        summary="where filters before count",
        payload={"count": 2, "eligible": False},
    )
    event_eligible = GameEvent(
        id=EventId(2),
        timing=TIMING,
        parent=None,
        actor=P1,
        targets=(),
        source_card=None,
        source_skill=None,
        summary="count after where",
        payload={"count": 2, "eligible": True},
    )
    assert (
        filtered.activation_count(
            state,
            owner=P1,
            skill=REPEAT_SKILL,
            instance=1,
            event=event_ineligible,
        )
        == 0
    )
    assert (
        filtered.activation_count(
            state,
            owner=P1,
            skill=REPEAT_SKILL,
            instance=1,
            event=event_eligible,
        )
        == 2
    )
    assert _invocations(recorder, REPEAT_SKILL) == []

    # The filtered pattern is a separate immutable value; dispatch uses the
    # class-declared pattern, so a fresh invalid-count unit check exercises
    # validation directly without altering the compiled skill.
    with pytest.raises(ValueError, match="non-negative integer"):
        filtered.activation_count(
            state,
            owner=P1,
            skill=REPEAT_SKILL,
            instance=1,
            event=GameEvent(
                id=EventId(3),
                timing=TIMING,
                parent=None,
                actor=P1,
                targets=(),
                source_card=None,
                source_skill=None,
                summary="invalid count",
                payload={"count": -1, "eligible": True},
            ),
        )
