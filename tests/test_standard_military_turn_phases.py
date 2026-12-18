"""Production turn-phase sequence, validation and phase lifecycle events."""

from typing import Any

import pytest

from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import EventRecord, InvocationRecord
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import SkillGrant
from sgs.rules.domain import BoundPlayer
from sgs.rules.sdk import (
    ContentRegistry,
    ExtensionPackage,
    General,
    RuleBook,
    Skill,
)
from sgs.rules.standard_military.dying import PEACH
from sgs.rules.standard_military.loop import (
    PHASE_END_EVENT,
    PHASE_START_EVENT,
    run_game,
)
from sgs.rules.standard_military.phases import (
    END_PHASE,
    JUDGE_PHASE,
    PREPARE_PHASE,
    TURN_PHASES,
    EndPhaseOutcome,
    JudgePhaseOutcome,
    PhaseRuleViolation,
    PreparePhaseOutcome,
    TurnPhaseRules,
)
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime

P1, P2 = PlayerId(1), PlayerId(2)
WATCH = SkillId("test.phase.watch")
START_SEEN: list[tuple[int, str, int]] = []
END_SEEN: list[tuple[int, str, int]] = []


class PhaseWatcher(General):
    id = "test.phase.watcher"
    name = "phase-watcher"
    faction = "test"
    max_health = 4

    watch = Skill("阶段观察", id=WATCH)

    @watch.trigger(PHASE_START_EVENT)
    async def on_start(self: BoundPlayer, event: Any) -> None:
        if event.payload.get("player") == int(self.id):
            START_SEEN.append((int(self.id), event.payload["phase"], event.payload["turn"]))

    @watch.trigger(PHASE_END_EVENT)
    async def on_end(self: BoundPlayer, event: Any) -> None:
        if event.payload.get("player") == int(self.id):
            END_SEEN.append((int(self.id), event.payload["phase"], event.payload["turn"]))


def _book() -> RuleBook:
    registry = ContentRegistry()
    package = ExtensionPackage.from_generals(
        name="test.turn-phases",
        version="1",
        generals=(PhaseWatcher,),
    )
    registry.install(package, digest="f" * 64)
    return RuleBook(registry.resolve())


def test_phase_rules_validate_entry_and_return_typed_quiet_outcomes() -> None:
    runtime, _basic, _recorder, _ids = _runtime({1: (), 2: ()}, seats=(1, 2))
    rules = TurnPhaseRules(runtime)
    state = runtime.state

    runtime.set_phase_context(1, P1, "play")
    with pytest.raises(PhaseRuleViolation, match="own entered draw phase"):
        drive(runtime, rules.resolve_draw_phase(P1))

    runtime.set_phase_context(1, P1, PREPARE_PHASE)
    assert drive(runtime, rules.resolve_prepare_phase(P1)) == PreparePhaseOutcome(P1)
    with pytest.raises(PhaseRuleViolation, match="own entered judge phase"):
        drive(runtime, rules.resolve_judge_phase(P1))

    runtime.set_phase_context(1, P1, JUDGE_PHASE)
    assert drive(runtime, rules.resolve_judge_phase(P1)) == JudgePhaseOutcome(P1, ())
    with pytest.raises(PhaseRuleViolation, match="own entered end phase"):
        drive(runtime, rules.resolve_end_phase(P1))

    runtime.set_phase_context(1, P1, END_PHASE)
    assert drive(runtime, rules.resolve_end_phase(P1)) == EndPhaseOutcome(P1)
    with pytest.raises(PhaseRuleViolation, match="own entered end phase"):
        drive(runtime, rules.resolve_end_phase(P2))

    runtime.set_phase_context(1, P2, END_PHASE)
    state.players[P2].alive = False
    with pytest.raises(PhaseRuleViolation, match="living player with positive health"):
        drive(runtime, rules.resolve_end_phase(P2))


def test_run_game_full_turn_dispatches_phase_events_and_runs_phase_triggers() -> None:
    START_SEEN.clear()
    END_SEEN.clear()
    runtime, _basic, recorder, _ids = _runtime({}, seats=(1, 2), triggers=_book())
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, WATCH))
    runtime.scheduler = TurnScheduler(
        TURN_PHASES, (P1, P2), lambda player: state.players[player].alive
    )

    result = drive(runtime, run_game(runtime, max_phases=12))

    assert result.stop_reason == "max_phases"
    assert result.phases_played == 12 and result.turns_started == 2
    assert result.actions_taken == 0
    assert state.current_player == P2 and state.current_phase == END_PHASE
    assert len(state.hand(P1)) == 2 and len(state.hand(P2)) == 2
    expected_own_phases = [(int(P1), phase, 1) for phase in TURN_PHASES]
    assert expected_own_phases == START_SEEN
    assert expected_own_phases == END_SEEN

    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    phase_events = [
        event for event in events if event.timing in (PHASE_START_EVENT, PHASE_END_EVENT)
    ]
    expected: list[tuple[str, PlayerId, str, int]] = []
    for turn, player in ((1, P1), (2, P2)):
        for phase in TURN_PHASES:
            expected.append((PHASE_START_EVENT, player, phase, turn))
            expected.append((PHASE_END_EVENT, player, phase, turn))
    assert [
        (event.timing, event.actor, event.payload["phase"], event.payload["turn"])
        for event in phase_events
    ] == expected
    assert all(event.targets == (event.actor,) for event in phase_events)
    invocations = [record for record in recorder.records if isinstance(record, InvocationRecord)]
    completed = [
        record for record in invocations if record.skill == WATCH and record.status == "completed"
    ]
    assert len(completed) == 24
    assert state.invariant_violations() == []


def test_run_game_rejects_phases_outside_the_turn_phase_contract() -> None:
    runtime, _basic, _recorder, _ids = _runtime({1: (PEACH,), 2: ()}, seats=(1, 2))
    state = runtime.state
    enter_play(runtime, 1, 1)
    runtime.scheduler = TurnScheduler(
        ("bogus",), (P1, P2), lambda player: state.players[player].alive
    )

    with pytest.raises(PhaseRuleViolation, match="prepare/judge/draw/play/discard/end"):
        drive(runtime, run_game(runtime))
