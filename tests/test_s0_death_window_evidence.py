"""Independent evidence for the death-process timing windows and terminal gate.

Source baseline: ``bahamut-2018.3-16 sn=118 O`` read together with the
inserted-settlement rule in ``sn=112``.  The oracle below derives expected
stage order and eligibility from those clauses, never from production helper
outputs:

* identity confirmation and the immediate terminal check precede death-time
  skills, leave-before skills, leave-field cleanup and killer consequences;
* when play continues, the deceased character's own grants and living grants
  may participate in ``death.time`` and ``death.before_leave`` only for those
  events, in usual seat order, while nested events get no such allowance;
* leave-field cleanup precedes non-self killer consequences, and the
  established ``death`` event is the post-cleanup death-after window where
  the deceased character no longer receives opportunities;
* an immediate terminal victory or a nested terminal during a death window
  stops all remaining death-process stages and outer settlement.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from typing import Any

from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import InvocationRecord
from sgs.engine.events import GameEvent
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.authoring import (
    CARDS_MOVED,
    DEATH_AFTER,
    DEATH_BEFORE_LEAVE,
    DEATH_TIME,
    BoundPlayer,
    General,
    Skill,
)
from sgs.rules.domain import (
    DEATH_AFTER_EVENT,
    DEATH_BEFORE_LEAVE_EVENT,
    DEATH_TIME_EVENT,
)
from sgs.rules.identity import Victory, VictoryReason, WinningSide
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.basic import EVADE, SLASH
from sgs.rules.standard_military.identity import (
    IDENTITY_DEATH_EVENT,
    IDENTITY_VICTORY_EVENT,
    identity_deaths,
    identity_victory,
)
from tests.helpers import drive, enter_play
from tests.test_standard_military_identity_rules import (
    P1,
    P2,
    P4,
    REBELS,
    _events,
    _identity_runtime,
)

TIME_SKILL = SkillId("test.s0-death-window/time")
LEAVE_SKILL = SkillId("test.s0-death-window/before-leave")
AFTER_SKILL = SkillId("test.s0-death-window/after")
NESTED_SKILL = SkillId("test.s0-death-window/nested-cards-moved")
ORDINARY_SKILL = SkillId("test.s0-death-window/ordinary")
ORDINARY_TIMING = "test.s0-death-window/ordinary-event"

WindowCallback = Callable[[str, BoundPlayer, GameEvent], Awaitable[None]]
Stage = tuple[str, int, bool, int, int]


def _install_probe(
    runtime: Any,
    stages: list[Stage],
    nested_calls: list[tuple[str, int]],
    ordinary_calls: list[int],
    *,
    window_players: tuple[PlayerId, ...],
    on_window: WindowCallback | None = None,
) -> None:
    async def record(label: str, owner: BoundPlayer, event: GameEvent) -> None:
        stages.append(
            (
                label,
                int(owner.id),
                owner.alive,
                len(owner.player(P4).hand),
                len(owner.player(P1).hand),
            )
        )
        if on_window is not None:
            await on_window(label, owner, event)

    class Probe(General):
        id = "test.s0-death-window.probe"
        name = "death-window-probe"
        faction = "test"
        max_health = 4

        time_skill = Skill("死亡时探针", id=TIME_SKILL)
        leave_skill = Skill("离场前探针", id=LEAVE_SKILL)
        after_skill = Skill("死亡后探针", id=AFTER_SKILL)
        nested_skill = Skill("嵌套牌移动探针", id=NESTED_SKILL)
        ordinary_skill = Skill("普通事件探针", id=ORDINARY_SKILL)

        @time_skill.trigger(DEATH_TIME)
        async def on_time(self: BoundPlayer, event: Any) -> None:
            await self.commit_skill()
            await record("time", self, event)

        @leave_skill.trigger(DEATH_BEFORE_LEAVE)
        async def on_before_leave(self: BoundPlayer, event: Any) -> None:
            await self.commit_skill()
            await record("before_leave", self, event)

        @after_skill.trigger(DEATH_AFTER)
        async def on_after(self: BoundPlayer, event: Any) -> None:
            await self.commit_skill()
            await record("after", self, event)

        @nested_skill.trigger(CARDS_MOVED)
        async def on_nested_move(self: BoundPlayer, event: Any) -> None:
            nested_calls.append((str(event.timing), int(self.id)))

        @ordinary_skill.trigger(ORDINARY_TIMING)
        async def on_ordinary(self: BoundPlayer, event: Any) -> None:
            del event
            ordinary_calls.append(int(self.id))

    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-death-window",
            version="1",
            generals=(Probe,),
        ),
        digest="a" * 64,
    )
    runtime.triggers = RuleBook(registry.resolve())
    for player in window_players:
        for skill in (TIME_SKILL, LEAVE_SKILL, AFTER_SKILL, ORDINARY_SKILL):
            runtime.grant_skill(player, skill)
    if P4 in window_players:
        runtime.grant_skill(P4, NESTED_SKILL)


@dataclass(frozen=True, slots=True)
class DeathWindowObservation:
    stages: tuple[Stage, ...]
    death_time_before_leave: bool
    leave_before_cleanup: bool
    cleanup_before_reward: bool
    reward_before_death_after: bool
    nested_dead_calls: tuple[tuple[str, int], ...]
    ordinary_calls_after_death: tuple[int, ...]
    dead_hand_after: int
    killer_hand_after: int
    living_draw_hand_after: int
    dead_after_invocation_statuses: tuple[str, ...]
    time_invocation_statuses: tuple[str, ...]
    invariants_clean: bool


def _expected_stages() -> tuple[Stage, ...]:
    return (
        ("time", int(P1), True, 2, 0),
        ("time", int(P4), False, 2, 0),
        ("before_leave", int(P1), True, 2, 0),
        ("before_leave", int(P4), False, 2, 0),
        ("after", int(P1), True, 0, 3),
    )


def _death_window_violations(observation: DeathWindowObservation) -> set[str]:
    """Check constraints distilled from sn=118 O and sn=112 insertion."""

    violations: set[str] = set()
    if observation.stages != _expected_stages():
        violations.add("DW1")
    if not (
        observation.death_time_before_leave
        and observation.leave_before_cleanup
        and observation.cleanup_before_reward
        and observation.reward_before_death_after
    ):
        violations.add("DW2")
    if observation.nested_dead_calls:
        violations.add("DW3")
    if observation.ordinary_calls_after_death != (int(P1),):
        violations.add("DW3")
    if (observation.dead_hand_after, observation.killer_hand_after) != (0, 3):
        violations.add("DW4")
    if observation.living_draw_hand_after != 1:
        violations.add("DW4")
    if observation.dead_after_invocation_statuses:
        violations.add("DW5")
    if not observation.time_invocation_statuses or any(
        status not in {"opportunity", "started", "committed", "completed"}
        for status in observation.time_invocation_statuses
    ):
        violations.add("DW5")
    if not observation.invariants_clean:
        violations.add("DW6")
    return violations


def test_nonterminal_death_windows_order_and_dead_owner_scope() -> None:
    stages: list[Stage] = []
    nested_calls: list[tuple[str, int]] = []
    ordinary_calls: list[int] = []

    async def on_window(label: str, owner: BoundPlayer, event: GameEvent) -> None:
        del event
        if label == "time" and owner.id == P4:
            await owner.player(P2).draw(1, message="死亡时探针：令存活者摸一张")

    runtime, rules, recorder, _ids = _identity_runtime({4: (SLASH, EVADE)})
    _install_probe(
        runtime,
        stages,
        nested_calls,
        ordinary_calls,
        window_players=(P1, P4),
        on_window=on_window,
    )
    state = runtime.state
    enter_play(runtime, P1, 1)

    drive(runtime, rules.context.resolve_damage(P1, P4, 4))

    events = _events(recorder)
    time_event = next(event for event in events if event.timing == DEATH_TIME_EVENT)
    leave_event = next(event for event in events if event.timing == DEATH_BEFORE_LEAVE_EVENT)
    after_event = next(event for event in events if event.timing == DEATH_AFTER_EVENT)
    nested_draw = next(
        event
        for event in events
        if event.timing == "cards_moved" and time_event.seq < event.seq < leave_event.seq
    )
    cleanup = next(
        event
        for event in events
        if event.timing == "cards_moved"
        and leave_event.seq < event.seq < after_event.seq
        and event.payload.get("reason") == "离场时同时处理角色的牌和标记"
    )
    settlement = next(event for event in events if event.timing == IDENTITY_DEATH_EVENT)
    reward = next(
        event
        for event in events
        if event.timing == "cards_moved" and cleanup.seq < event.seq < settlement.seq
    )

    drive(
        runtime,
        runtime.dispatch(
            ORDINARY_TIMING,
            actor=P1,
            targets=(),
            summary="死亡后普通事件探针",
        ),
    )

    invocations = [record for record in recorder.records if isinstance(record, InvocationRecord)]
    observation = DeathWindowObservation(
        stages=tuple(stages),
        death_time_before_leave=time_event.seq < nested_draw.seq < leave_event.seq,
        leave_before_cleanup=leave_event.seq < cleanup.seq,
        cleanup_before_reward=cleanup.seq < reward.seq,
        reward_before_death_after=settlement.seq < after_event.seq,
        nested_dead_calls=tuple(nested_calls),
        ordinary_calls_after_death=tuple(ordinary_calls),
        dead_hand_after=len(state.hand(P4)),
        killer_hand_after=len(state.hand(P1)),
        living_draw_hand_after=len(state.hand(P2)),
        dead_after_invocation_statuses=tuple(
            record.status
            for record in invocations
            if record.skill == AFTER_SKILL and record.owner == P4
        ),
        time_invocation_statuses=tuple(
            record.status
            for record in invocations
            if record.skill == TIME_SKILL and record.owner == P4
        ),
        invariants_clean=state.invariant_violations() == [],
    )
    assert _death_window_violations(observation) == set(), observation

    assert time_event.payload == {"target": int(P4), "source": int(P1)}
    assert leave_event.payload == {"target": int(P4), "source": int(P1)}
    assert after_event.payload == {"target": int(P4), "source": int(P1)}
    assert all(
        record.owner in {P1, P4}
        for record in invocations
        if record.skill in {TIME_SKILL, LEAVE_SKILL, AFTER_SKILL}
    )
    assert all(record.owner == P1 for record in invocations if record.skill == AFTER_SKILL)


def test_death_window_counterfactual_mutations_are_rejected_by_same_oracle() -> None:
    correct = DeathWindowObservation(
        stages=_expected_stages(),
        death_time_before_leave=True,
        leave_before_cleanup=True,
        cleanup_before_reward=True,
        reward_before_death_after=True,
        nested_dead_calls=(),
        ordinary_calls_after_death=(int(P1),),
        dead_hand_after=0,
        killer_hand_after=3,
        living_draw_hand_after=1,
        dead_after_invocation_statuses=(),
        time_invocation_statuses=("opportunity", "started", "committed", "completed"),
        invariants_clean=True,
    )
    assert _death_window_violations(correct) == set()
    assert "DW1" in _death_window_violations(
        replace(correct, stages=tuple(reversed(correct.stages)))
    )
    assert "DW2" in _death_window_violations(replace(correct, death_time_before_leave=False))
    assert "DW2" in _death_window_violations(replace(correct, cleanup_before_reward=False))
    assert "DW3" in _death_window_violations(
        replace(correct, nested_dead_calls=(("cards_moved", int(P2)),))
    )
    assert "DW3" in _death_window_violations(
        replace(correct, ordinary_calls_after_death=(int(P1), int(P2)))
    )
    assert "DW4" in _death_window_violations(replace(correct, dead_hand_after=2))
    assert "DW4" in _death_window_violations(replace(correct, killer_hand_after=0))
    assert "DW5" in _death_window_violations(
        replace(correct, dead_after_invocation_statuses=("completed",))
    )
    assert "DW6" in _death_window_violations(replace(correct, invariants_clean=False))


def test_terminal_identity_victory_runs_before_death_windows_and_cleanup() -> None:
    stages: list[Stage] = []
    nested_calls: list[tuple[str, int]] = []
    ordinary_calls: list[int] = []
    runtime, rules, recorder, _ids = _identity_runtime({1: (SLASH,)})
    _install_probe(
        runtime,
        stages,
        nested_calls,
        ordinary_calls,
        window_players=(P1, P4),
    )
    state = runtime.state
    lord_hand_before = state.hand(P1)
    lord_grants = tuple(state.players[P1].skills)
    assert lord_grants
    runtime.change_health(P1, -4, reason="test setup: lord at one health")
    enter_play(runtime, P4, 1)

    outcome = drive(runtime, rules.context.resolve_damage(P4, P1, 1))

    victory = Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert outcome == victory and identity_victory(runtime) == victory
    assert stages == [] and nested_calls == [] and ordinary_calls == []
    assert state.hand(P1) == lord_hand_before
    assert tuple(state.players[P1].skills) == lord_grants
    timings = [event.timing for event in _events(recorder)]
    assert DEATH_TIME_EVENT not in timings
    assert DEATH_BEFORE_LEAVE_EVENT not in timings
    assert DEATH_AFTER_EVENT not in timings
    assert IDENTITY_VICTORY_EVENT in timings
    assert state.players[P1].alive is False
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []


def test_nested_terminal_during_death_time_absorbs_outer_death_flow() -> None:
    stages: list[Stage] = []
    nested_calls: list[tuple[str, int]] = []
    ordinary_calls: list[int] = []

    async def kill_lord_during_death_time(label: str, owner: BoundPlayer, event: GameEvent) -> None:
        del event
        if label == "time" and owner.id == P4:
            await owner.damage(owner.player(P1), 1)

    runtime, rules, recorder, _ids = _identity_runtime({4: (SLASH, EVADE)})
    _install_probe(
        runtime,
        stages,
        nested_calls,
        ordinary_calls,
        window_players=(P1, P4),
        on_window=kill_lord_during_death_time,
    )
    state = runtime.state
    runtime.change_health(P1, -4, reason="test setup: lord at one health")
    enter_play(runtime, P1, 1)

    outcome = drive(runtime, rules.context.resolve_damage(P1, P4, 4))

    victory = Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert outcome == victory and identity_victory(runtime) == victory
    assert stages == [
        ("time", int(P1), True, 2, 0),
        ("time", int(P4), False, 2, 0),
    ]
    assert nested_calls == []
    assert len(state.hand(P4)) == 2
    assert state.hand(P1) == ()
    assert not state.players[P1].alive and not state.players[P4].alive
    timings = [event.timing for event in _events(recorder)]
    assert timings.count(DEATH_TIME_EVENT) == 1
    assert DEATH_BEFORE_LEAVE_EVENT not in timings
    assert DEATH_AFTER_EVENT not in timings
    assert IDENTITY_VICTORY_EVENT in timings
    victory_event = next(
        event for event in _events(recorder) if event.timing == IDENTITY_VICTORY_EVENT
    )
    assert not [event for event in _events(recorder) if event.seq > victory_event.seq]
    assert [item.consequences.deceased for item in identity_deaths(runtime)] == [P1]
    assert state.invariant_violations() == []
