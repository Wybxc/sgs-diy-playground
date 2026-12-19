"""Damage windows survive nonterminal source/target death per historical H/O sections."""

from __future__ import annotations

from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import EventRecord, StateRecord
from sgs.engine.events import GameEvent, TriggerInvocation, TriggerSource
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState
from sgs.rules.domain.context_profiles import wrap_runtime_context
from sgs.rules.domain.dying import die
from sgs.rules.standard_military.identity import identity_victory
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import drive, enter_play
from tests.test_standard_military_identity_rules import (
    P2,
    P4,
    P5,
    _identity_runtime,
)


class NestedDamageDuringBefore(TriggerSource):
    """Resolve one nested lethal damage instance while an outer before window is open."""

    def __init__(
        self,
        *,
        outer_target: PlayerId,
        outer_amount: int,
        nested_source: PlayerId,
        nested_target: PlayerId,
    ) -> None:
        self.outer_target = outer_target
        self.outer_amount = outer_amount
        self.nested_source = nested_source
        self.nested_target = nested_target
        self.applied = False

    def collect(
        self, timing: str, event: GameEvent, state: GameState
    ) -> tuple[TriggerInvocation, ...]:
        del state
        if (
            self.applied
            or timing != "damage.before"
            or event.targets != (self.outer_target,)
            or event.payload.get("amount") != self.outer_amount
        ):
            return ()

        async def handle(
            runtime: GameRuntime, event: GameEvent, player: PlayerId, instance: int | None
        ) -> None:
            del event, player, instance
            self.applied = True
            await wrap_runtime_context(runtime).resolve_damage(
                self.nested_source,
                self.nested_target,
                4,
                source_skill=SkillId("test.damage-death/nested-lethal"),
            )

        return (
            TriggerInvocation(
                skill=SkillId("test.damage-death/nested-lethal"),
                player=P2,
                instance=None,
                order=(0, 0, 0),
                handler=handle,
                declaration_id="test.damage-death/nested-lethal",
            ),
        )


def _events(recorder: MemoryRecorder) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


def test_target_dying_during_before_window_still_completes_outer_damage_timings() -> None:
    runtime, rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    trigger = NestedDamageDuringBefore(
        outer_target=P4,
        outer_amount=1,
        nested_source=P2,
        nested_target=P4,
    )
    runtime.triggers = trigger
    enter_play(runtime, P2, 1)

    outcome = drive(runtime, rules.context.resolve_damage(P2, P4, 1))

    assert trigger.applied
    assert outcome.requested == 1 and outcome.dealt == 1
    assert outcome.hp_before == 0 and outcome.hp_reduced == 0
    assert outcome.hp_after_application == 0 and outcome.hp_after_resolution == 0
    assert outcome.dying is None and not outcome.alive_after_resolution
    assert not state.players[P4].alive and state.players[P4].health == 0
    assert identity_victory(runtime) is None
    events = _events(recorder)
    before = sorted(
        (event for event in events if event.timing == "damage.before"),
        key=lambda event: event.seq,
    )
    after = sorted(
        (event for event in events if event.timing == "damage.after"),
        key=lambda event: event.seq,
    )
    assert len(before) == 2 and len(after) == 2
    assert [event.payload["amount"] for event in before] == [1, 4]
    outer_after = after[-1]
    assert outer_after.payload["amount"] == 1
    assert outer_after.payload["alive"] is False
    assert outer_after.payload["health_after"] == 0
    assert state.invariant_violations() == []


def test_source_dying_during_before_window_still_completes_outer_damage_timings() -> None:
    runtime, rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    trigger = NestedDamageDuringBefore(
        outer_target=P5,
        outer_amount=1,
        nested_source=P2,
        nested_target=P2,
    )
    runtime.triggers = trigger
    enter_play(runtime, P2, 1)

    outcome = drive(runtime, rules.context.resolve_damage(P2, P5, 1))

    assert trigger.applied
    assert not state.players[P2].alive
    assert state.players[P2].health == 0
    assert outcome.dealt == 1 and outcome.hp_reduced == 1
    assert state.players[P5].health == 3 and outcome.alive_after_resolution
    assert identity_victory(runtime) is None
    after = sorted(
        (event for event in _events(recorder) if event.timing == "damage.after"),
        key=lambda event: event.seq,
    )
    assert len(after) == 2
    assert after[-1].actor == P2 and after[-1].targets == (P5,)
    assert after[-1].payload["alive"] is True
    assert state.invariant_violations() == []


def test_death_flow_sets_positive_health_to_zero_before_departure() -> None:
    runtime, rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    assert state.players[P4].health == 4

    drive(runtime, die(rules.context, P4, None))

    assert not state.players[P4].alive
    assert state.players[P4].health == 0
    assert identity_victory(runtime) is None
    records = recorder.records
    death = next(
        record for record in records if isinstance(record, EventRecord) and record.timing == "death"
    )
    health_records = [
        record
        for record in records
        if isinstance(record, StateRecord)
        and record.seq < death.seq
        and any(operation.path == ("players", "4", "health") for operation in record.operations)
    ]
    assert health_records and health_records[-1].reason == "死亡流程将体力改为0"
    assert state.invariant_violations() == []
