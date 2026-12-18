"""Production 貂蝉·闭月 trigger on the owner's end phase start."""

from __future__ import annotations

from typing import Any

from generals.diao_chan import BIYUE, DiaoChan
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import SkillGrant
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.loop import PLAY_ACTION_REASON, run_game
from sgs.rules.standard_military.phases import END_PHASE, TURN_PHASES
from tests.helpers import ScriptedPolicy, drive
from tests.test_standard_military_basic_rules import _runtime

P1, P2 = PlayerId(1), PlayerId(2)


def _book(*generals: type[object]) -> RuleBook:
    registry = ContentRegistry()
    package = ExtensionPackage.from_generals(
        name="test.production-biyue",
        version="1",
        generals=generals,
    )
    registry.install(package, digest="e" * 64)
    return RuleBook(registry.resolve())


def _grant(state: Any, player: PlayerId, skill: Any) -> None:
    state.players[player].skills.append(SkillGrant(1, skill))


def _chooser(accept: bool) -> Any:
    def choose(_observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        reason = request.context.reason
        if reason == PLAY_ACTION_REASON:
            ending = next(option for option in view.options if option.label == "结束出牌")
            return pick(ending.handle)
        if reason == "standard.biyue/activate":
            assert [option.label for option in view.options] == ["发动【闭月】", "不发动"]
            return pick(view.options[0 if accept else 1].handle)
        raise AssertionError(f"unexpected decision {reason}")

    return choose


def test_biyue_asks_commits_and_draws_one_at_end_phase_start() -> None:
    runtime, _basic, recorder, _ids = _runtime(
        {},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(_chooser(True))},
        triggers=_book(DiaoChan),
    )
    state = runtime.state
    _grant(state, P1, BIYUE)
    runtime.scheduler = TurnScheduler(
        TURN_PHASES, (P1, P2), lambda player: state.players[player].alive
    )

    result = drive(runtime, run_game(runtime, max_phases=6))

    assert result.stop_reason == "max_phases"
    assert result.phases_played == 6
    assert len(state.hand(P1)) == 3  # base draw 2 + 闭月 draw 1
    assert len(state.hand(P2)) == 0
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    invoke = [record for record in decisions if record.context == "standard.biyue/activate"]
    assert len(invoke) == 1
    assert invoke[0].player == P1 and invoke[0].source_skill == BIYUE
    assert invoke[0].invocation_id is not None
    invocations = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == BIYUE
    ]
    assert [record.status for record in invocations] == [
        "opportunity",
        "started",
        "committed",
        "completed",
    ]
    assert {record.invocation_id for record in invocations} == {invoke[0].invocation_id}
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    phase_events = [
        event
        for event in events
        if event.timing in ("phase.start", "phase.end") and event.payload.get("phase") == END_PHASE
    ]
    assert [(event.timing, event.actor) for event in phase_events] == [
        ("phase.start", P1),
        ("phase.end", P1),
    ]
    assert phase_events[0].seq < invoke[0].seq < phase_events[1].seq
    used = [event for event in events if event.timing == "skill_used"]
    assert len(used) == 1
    assert used[0].source_skill == BIYUE and used[0].actor == P1
    assert used[0].payload["drawn"] == 1
    drawn = [
        event
        for event in events
        if event.timing == "cards_drawn" and event.source_skill == BIYUE and event.actor == P1
    ]
    assert len(drawn) == 1 and drawn[0].payload["count"] == 1
    assert state.invariant_violations() == []


def test_biyue_decline_records_declined_and_draws_nothing() -> None:
    runtime, _basic, recorder, _ids = _runtime(
        {},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(_chooser(False))},
        triggers=_book(DiaoChan),
    )
    state = runtime.state
    _grant(state, P1, BIYUE)
    runtime.scheduler = TurnScheduler(
        TURN_PHASES, (P1, P2), lambda player: state.players[player].alive
    )

    drive(runtime, run_game(runtime, max_phases=6))

    assert len(state.hand(P1)) == 2
    invocations = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == BIYUE
    ]
    assert [record.status for record in invocations] == [
        "opportunity",
        "started",
        "declined",
        "completed",
    ]
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    assert not any(event.timing == "skill_used" for event in events)
    assert not any(
        event.timing == "cards_drawn" and event.source_skill == BIYUE for event in events
    )


def test_biyue_does_not_open_on_another_players_end_phase_start() -> None:
    runtime, _basic, recorder, _ids = _runtime(
        {},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(_chooser(True)), P2: ScriptedPolicy(_chooser(True))},
        triggers=_book(DiaoChan),
    )
    state = runtime.state
    _grant(state, P1, BIYUE)
    runtime.scheduler = TurnScheduler(
        TURN_PHASES, (P1, P2), lambda player: state.players[player].alive
    )

    drive(runtime, run_game(runtime, max_phases=12))

    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    end_starts = [
        event
        for event in events
        if event.timing == "phase.start" and event.payload.get("phase") == END_PHASE
    ]
    assert [(event.actor, event.payload["player"]) for event in end_starts] == [
        (P1, int(P1)),
        (P2, int(P2)),
    ]
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    invoke = [record for record in decisions if record.context == "standard.biyue/activate"]
    assert len(invoke) == 1 and invoke[0].player == P1
    assert len(state.hand(P1)) == 3
    assert len(state.hand(P2)) == 2
    invocations = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == BIYUE
    ]
    assert len(invocations) == 4
    assert state.invariant_violations() == []
