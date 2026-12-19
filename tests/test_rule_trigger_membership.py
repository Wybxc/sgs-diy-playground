"""Same-timing trigger membership follows live grants and state conditions."""

from __future__ import annotations

from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import InvocationRecord
from sgs.engine.events import GameEvent, TriggerInvocation, TriggerSource
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState
from tests.helpers import build_runtime, drive

P1 = PlayerId(1)
TIMING = "test.membership/check"
GRANTED = SkillId("test.membership/granted")
MARK_NAMESPACE = "test.membership"
MARK_NAME = "ready"


class DynamicMembershipSource(TriggerSource):
    """Synthetic rule source exposing a trigger only after a same-timing grant."""

    def __init__(self, log: list[str]) -> None:
        self.log = log

    async def grant(
        self,
        runtime: GameRuntime,
        event: GameEvent,
        player: PlayerId,
        instance: int | None,
    ) -> None:
        del event, instance
        self.log.append("grantor")
        runtime.grant_skill(player, GRANTED)

    async def granted(
        self,
        runtime: GameRuntime,
        event: GameEvent,
        player: PlayerId,
        instance: int | None,
    ) -> None:
        del runtime, event, player, instance
        self.log.append("granted")

    def collect(
        self, timing: str, event: GameEvent, state: GameState
    ) -> tuple[TriggerInvocation, ...]:
        del event
        if timing != TIMING:
            return ()
        invocations = [
            TriggerInvocation(
                skill=SkillId("test.membership/grantor"),
                player=P1,
                instance=None,
                order=(0, 0, 0),
                handler=self.grant,
                declaration_id="test.membership/grantor",
            )
        ]
        for grant in state.players[P1].skills:
            if grant.skill == GRANTED:
                invocations.append(
                    TriggerInvocation(
                        skill=GRANTED,
                        player=P1,
                        instance=grant.instance,
                        order=(0, 1, 0),
                        handler=self.granted,
                        declaration_id="test.membership/granted",
                    )
                )
        return tuple(invocations)


class LiveConditionSource(TriggerSource):
    """Synthetic rule source exposing a second trigger once state becomes ready."""

    def __init__(self, log: list[str]) -> None:
        self.log = log

    async def open(
        self,
        runtime: GameRuntime,
        event: GameEvent,
        player: PlayerId,
        instance: int | None,
    ) -> None:
        del event, instance
        self.log.append("open")
        runtime.set_mark(player, MARK_NAMESPACE, MARK_NAME, 1)

    async def later(
        self,
        runtime: GameRuntime,
        event: GameEvent,
        player: PlayerId,
        instance: int | None,
    ) -> None:
        del runtime, event, player, instance
        self.log.append("later")

    def collect(
        self, timing: str, event: GameEvent, state: GameState
    ) -> tuple[TriggerInvocation, ...]:
        del event
        if timing != TIMING:
            return ()
        invocations = [
            TriggerInvocation(
                skill=SkillId("test.membership/open"),
                player=P1,
                instance=None,
                order=(0, 0, 0),
                handler=self.open,
                declaration_id="test.membership/open",
            )
        ]
        if state.marks.get((P1, MARK_NAMESPACE, MARK_NAME), 0):
            invocations.append(
                TriggerInvocation(
                    skill=SkillId("test.membership/later"),
                    player=P1,
                    instance=None,
                    order=(0, 1, 0),
                    handler=self.later,
                    declaration_id="test.membership/later",
                )
            )
        return tuple(invocations)


def test_same_timing_grant_joins_window_and_runs_once() -> None:
    log: list[str] = []
    runtime, _rules, recorder = build_runtime(generals=("关羽", "张飞"))
    runtime.state.players[P1].skills.clear()
    runtime.triggers = DynamicMembershipSource(log)

    event = drive(
        runtime,
        runtime.dispatch(TIMING, actor=P1, targets=(), summary="dynamic grant probe"),
    )

    assert log == ["grantor", "granted"]
    [grant] = runtime.state.players[P1].skills
    assert grant.skill == GRANTED
    invocations = [record for record in recorder.ordered() if isinstance(record, InvocationRecord)]
    assert [
        (record.status, record.owner, record.skill, record.instance) for record in invocations
    ] == [
        ("opportunity", P1, GRANTED, grant.instance),
        ("started", P1, GRANTED, grant.instance),
        ("completed", P1, GRANTED, grant.instance),
    ]
    assert all(record.event_id == event.id for record in invocations)


def test_same_timing_condition_becoming_true_joins_window() -> None:
    log: list[str] = []
    runtime, _rules, _recorder = build_runtime(generals=("关羽", "张飞"))
    runtime.state.players[P1].skills.clear()
    runtime.triggers = LiveConditionSource(log)

    drive(
        runtime,
        runtime.dispatch(TIMING, actor=P1, targets=(), summary="dynamic condition probe"),
    )

    assert log == ["open", "later"]
    assert runtime.mark(P1, MARK_NAMESPACE, MARK_NAME) == 1
