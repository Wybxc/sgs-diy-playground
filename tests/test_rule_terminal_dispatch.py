"""Terminal closure stops later triggers in the same event dispatch."""

from __future__ import annotations

from sgs.contracts.ids import PlayerId, SkillId
from sgs.engine.events import GameEvent, TriggerInvocation, TriggerSource
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState
from sgs.rules.domain.context_profiles import wrap_runtime_context
from sgs.rules.identity import Victory, VictoryReason, WinningSide
from sgs.rules.standard_military.identity import identity_victory
from tests.helpers import drive, enter_play
from tests.test_standard_military_identity_rules import P1, P3, P4, REBELS, _identity_runtime

TIMING = "test.terminal-dispatch/probe"


class TwoTriggerSource(TriggerSource):
    def __init__(self, calls: list[str]) -> None:
        self.calls = calls

    async def kill_lord(
        self,
        runtime: GameRuntime,
        event: GameEvent,
        player: PlayerId,
        instance: int | None,
    ) -> None:
        del event, player, instance
        self.calls.append("first")
        await wrap_runtime_context(runtime).resolve_damage(P4, P1, 4)

    async def second(
        self,
        runtime: GameRuntime,
        event: GameEvent,
        player: PlayerId,
        instance: int | None,
    ) -> None:
        del runtime, event, player, instance
        self.calls.append("second")

    def collect(
        self, timing: str, event: GameEvent, state: GameState
    ) -> tuple[TriggerInvocation, ...]:
        del event, state
        if timing != TIMING:
            return ()
        return (
            TriggerInvocation(
                skill=SkillId("test.terminal-dispatch/first"),
                player=P4,
                instance=None,
                order=(0, 0, 0),
                handler=self.kill_lord,
                declaration_id="test.terminal-dispatch/first",
            ),
            TriggerInvocation(
                skill=SkillId("test.terminal-dispatch/second"),
                player=P3,
                instance=None,
                order=(1, 0, 0),
                handler=self.second,
                declaration_id="test.terminal-dispatch/second",
            ),
        )


def test_same_event_stops_remaining_living_triggers_after_terminal_victory() -> None:
    runtime, _rules, _recorder, _ids = _identity_runtime({})
    state = runtime.state
    calls: list[str] = []
    runtime.triggers = TwoTriggerSource(calls)
    runtime.change_health(P1, -4, reason="test setup")
    enter_play(runtime, P4, 1)

    drive(
        runtime,
        runtime.dispatch(
            TIMING,
            actor=P4,
            targets=(),
            summary="terminal dispatch probe",
        ),
    )

    assert calls == ["first"]
    assert not state.players[P1].alive
    assert state.players[P3].alive and state.players[P4].alive
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
