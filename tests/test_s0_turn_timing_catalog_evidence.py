"""Independent evidence for the identity-mode turn and phase timing catalog.

Source baseline: ``bahamut-2018.3-16 sn=115 A.6`` (identity six-phase table,
turn-start-after 1..9, per-phase before-start/start/end, draw start 1/2 and
draw body, turn-end-before 1..7) with ``sn=113`` (skipping a phase suppresses
all timings of that phase; extra phases are not inserted flow phases) and
``sn=118 O`` (departure during a turn finishes the open event and jumps to
turn-end-before 1..).

The oracle below derives the legal event order and observable trigger slots
from those clauses rather than from production helper output.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, ClassVar

from generals.xu_chu import LUOYI, XuChu
from generals.zhang_liao import TU_XI, ZhangLiao
from generals.zhou_yu import YINGZI, ZhouYu
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import EventRecord, InvocationRecord, RuleEffectRecord
from sgs.engine.scheduler import TurnScheduler
from sgs.rules.authoring import (
    DRAW_PHASE_BODY,
    DRAW_PHASE_START_SECOND,
    PHASE_BEFORE_START,
    PHASE_START,
    TURN_AFTER_START,
    TURN_BEFORE_END,
    BoundPlayer,
    General,
    Skill,
)
from sgs.rules.domain import (
    DRAW_PHASE_BODY_EVENT,
    DRAW_PHASE_START_SECOND_EVENT,
    TURN_AFTER_START_EVENT,
    TURN_AFTER_START_SLOTS,
    TURN_BEFORE_END_EVENT,
    TURN_BEFORE_END_SLOTS,
    RuleEffectUntil,
)
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, ModifierOp, ModifierSpec, RuleBook
from sgs.rules.standard_military.loop import (
    PHASE_BEFORE_START_EVENT,
    PHASE_END_EVENT,
    PHASE_SKIPPED_EVENT,
    PHASE_START_EVENT,
    TURN_END_EVENT,
    run_game,
)
from sgs.rules.standard_military.phases import DISCARD_PHASE, DRAW_PHASE, TURN_PHASES
from tests.helpers import drive
from tests.test_standard_military_basic_rules import _runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)

PROBE_SKILL = SkillId("test.s0-turn-catalog/probe")
DEPART_SKILL = SkillId("test.s0-turn-catalog/depart")
START_DEPART_SKILL = SkillId("test.s0-turn-catalog/start-depart")
SKIP_SKILL = SkillId("test.s0-turn-catalog/skip-discard")
SCOPED_SKILL = SkillId("test.s0-turn-catalog/turn-scoped")

_CATALOG_TIMINGS = frozenset(
    {
        TURN_AFTER_START_EVENT,
        PHASE_BEFORE_START_EVENT,
        PHASE_START_EVENT,
        DRAW_PHASE_START_SECOND_EVENT,
        DRAW_PHASE_BODY_EVENT,
        PHASE_END_EVENT,
        TURN_BEFORE_END_EVENT,
        TURN_END_EVENT,
    }
)


@dataclass(frozen=True, slots=True)
class TurnTimingObservation:
    sequence: tuple[tuple[str, int, str], ...]
    trigger_calls: tuple[tuple[str, int], ...]
    draw_body_before_draw: bool
    turn_end_count: int
    invariants_clean: bool


def _expected_sequence(
    phase_order: tuple[str, ...] = TURN_PHASES,
    *,
    scheduled_skipped: frozenset[str] = frozenset(),
    before_start_skipped: frozenset[str] = frozenset(),
    phased_early_phase: str | None = None,
) -> tuple[tuple[str, int, str], ...]:
    sequence: list[tuple[str, int, str]] = [
        (TURN_AFTER_START_EVENT, slot, "") for slot in TURN_AFTER_START_SLOTS
    ]
    for phase in phase_order:
        if phase in scheduled_skipped:
            # A scheduled skip consumes the job without entering phase
            # windows; a before-start skip still opened its own before-start
            # window and emitted phase.skipped but no phase.start/end.
            continue
        sequence.append((PHASE_BEFORE_START_EVENT, 0, phase))
        if phase in before_start_skipped:
            continue
        sequence.append((PHASE_START_EVENT, 0, phase))
        if phase == DRAW_PHASE:
            sequence.append((DRAW_PHASE_START_SECOND_EVENT, 0, phase))
            sequence.append((DRAW_PHASE_BODY_EVENT, 0, phase))
        sequence.append((PHASE_END_EVENT, 0, phase))
        if phased_early_phase == phase:
            break
    sequence.extend((TURN_BEFORE_END_EVENT, slot, "") for slot in TURN_BEFORE_END_SLOTS)
    sequence.append((TURN_END_EVENT, 0, phased_early_phase or "end"))
    return tuple(sequence)


def _timing_violations(
    observation: TurnTimingObservation,
    *,
    expected_sequence: tuple[tuple[str, int, str], ...],
    expected_calls: tuple[tuple[str, int], ...],
) -> set[str]:
    violations: set[str] = set()
    if observation.sequence != expected_sequence:
        violations.add("TC1")
    if observation.trigger_calls != expected_calls:
        violations.add("TC2")
    if not observation.draw_body_before_draw:
        violations.add("TC3")
    if observation.turn_end_count != 1:
        violations.add("TC4")
    if not observation.invariants_clean:
        violations.add("TC5")
    return violations


class TimingProbe(General):
    id = "test.s0-turn-catalog.probe"
    name = "timing-probe"
    faction = "test"
    max_health = 4

    probe = Skill("时机探针", id=PROBE_SKILL)

    @probe.trigger(TURN_AFTER_START)
    async def on_turn_after_start(self: BoundPlayer, event: Any) -> None:
        del self
        TimingProbe.calls.append((TURN_AFTER_START_EVENT, int(event.payload["slot"])))

    @probe.trigger(TURN_BEFORE_END)
    async def on_turn_before_end(self: BoundPlayer, event: Any) -> None:
        del self
        TimingProbe.calls.append((TURN_BEFORE_END_EVENT, int(event.payload["slot"])))

    @probe.trigger(DRAW_PHASE_START_SECOND)
    async def on_draw_start_second(self: BoundPlayer, event: Any) -> None:
        del self, event
        TimingProbe.calls.append((DRAW_PHASE_START_SECOND_EVENT, 0))

    @probe.trigger(DRAW_PHASE_BODY)
    async def on_draw_body(self: BoundPlayer, event: Any) -> None:
        del self, event
        TimingProbe.calls.append((DRAW_PHASE_BODY_EVENT, 0))

    calls: ClassVar[list[tuple[str, int]]] = []


class DiscardSkipper(General):
    id = "test.s0-turn-catalog.skip-discard"
    name = "discard-skipper"
    faction = "test"
    max_health = 4

    skip = Skill("跳过弃牌", id=SKIP_SKILL)

    @skip.trigger(
        PHASE_BEFORE_START.where(
            lambda owner, event: (
                event.payload.get("player") == int(owner.id)
                and event.payload.get("phase") == DISCARD_PHASE
            )
        )
    )
    async def on_skip(self: BoundPlayer, event: Any) -> None:
        del event
        await self.commit_skill()
        await self.skip_current_phase(message="测试：跳过弃牌阶段")


class PrepareDeparture(General):
    id = "test.s0-turn-catalog.depart"
    name = "prepare-departure"
    faction = "test"
    max_health = 4

    depart = Skill("准备阶段离场", id=DEPART_SKILL)

    @depart.trigger(
        PHASE_START.where(
            lambda owner, event: (
                event.payload.get("player") == int(owner.id)
                and event.payload.get("phase") == "prepare"
            )
        )
    )
    async def on_depart(self: BoundPlayer, event: Any) -> None:
        del event
        await self.commit_skill()
        await self.damage(self, 4)


class StartDeparture(General):
    id = "test.s0-turn-catalog.start-departure"
    name = "start-departure"
    faction = "test"
    max_health = 4

    depart = Skill("回合开始后离场", id=START_DEPART_SKILL)

    @depart.trigger(
        TURN_AFTER_START.where(
            lambda owner, event: event.actor == owner.id and int(event.payload.get("slot", 0)) == 1
        )
    )
    async def on_depart(self: BoundPlayer, event: Any) -> None:
        del event
        await self.commit_skill()
        await self.damage(self, 4)


class TurnScopedProbe(General):
    id = "test.s0-turn-catalog.scoped"
    name = "turn-scoped-probe"
    faction = "test"
    max_health = 4

    scoped = Skill("本回合修正", id=SCOPED_SKILL)

    @scoped.trigger(
        PHASE_START.where(
            lambda owner, event: event.actor == owner.id and event.payload.get("phase") == "prepare"
        )
    )
    async def apply_scoped(self: BoundPlayer, event: Any) -> None:
        del event
        await self.commit_skill()
        await self.apply_rule_effect(
            ModifierSpec(
                key="draw_count",
                layer=0,
                priority=0,
                op=ModifierOp.ADD,
                value=1,
                reason="测试：本回合内额定摸牌+1",
            ),
            until=RuleEffectUntil(TURN_BEFORE_END.timing, subject=self.id),
        )

    @scoped.trigger(TURN_BEFORE_END)
    async def observe_before_end(self: BoundPlayer, event: Any) -> None:
        del self, event


def _book(*generals: type[General]) -> RuleBook:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-turn-timing-catalog",
            version="1",
            generals=generals,
        ),
        digest="4" * 64,
    )
    return RuleBook(registry.resolve())


def _events(recorder: Any) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


def _sequence(events: list[EventRecord]) -> tuple[tuple[str, int, str], ...]:
    result: list[tuple[str, int, str]] = []
    for event in events:
        if event.timing not in _CATALOG_TIMINGS:
            continue
        if event.actor != P1:
            continue
        slot = (
            int(event.payload.get("slot", 0))
            if event.timing
            in {
                TURN_AFTER_START_EVENT,
                TURN_BEFORE_END_EVENT,
            }
            else 0
        )
        phase = (
            str(event.payload.get("phase", ""))
            if event.timing
            not in {
                TURN_AFTER_START_EVENT,
                TURN_BEFORE_END_EVENT,
            }
            else ""
        )
        result.append((event.timing, slot, phase))
    return tuple(result)


def _expected_calls(include_draw: bool = True) -> tuple[tuple[str, int], ...]:
    calls = [(TURN_AFTER_START_EVENT, slot) for slot in TURN_AFTER_START_SLOTS]
    if include_draw:
        calls.append((DRAW_PHASE_START_SECOND_EVENT, 0))
        calls.append((DRAW_PHASE_BODY_EVENT, 0))
    calls.extend((TURN_BEFORE_END_EVENT, slot) for slot in TURN_BEFORE_END_SLOTS)
    return tuple(calls)


def test_complete_turn_timing_catalog_matches_independent_order_oracle() -> None:
    TimingProbe.calls = []
    runtime, _basic, recorder, _ids = _runtime(
        {},
        seats=(1, 2),
        triggers=_book(TimingProbe),
    )
    state = runtime.state
    runtime.grant_skill(P1, PROBE_SKILL)
    runtime.scheduler = TurnScheduler(
        TURN_PHASES,
        (P1, P2),
        lambda player: state.players[player].alive,
    )

    result = drive(runtime, run_game(runtime, max_phases=len(TURN_PHASES)))

    events = _events(recorder)
    draw_body = next(
        event for event in events if event.timing == DRAW_PHASE_BODY_EVENT and event.actor == P1
    )
    draw_fact = next(
        event for event in events if event.timing == "cards_drawn" and event.actor == P1
    )
    draw_end = next(
        event
        for event in events
        if event.timing == PHASE_END_EVENT
        and event.actor == P1
        and event.payload.get("phase") == DRAW_PHASE
    )
    observation = TurnTimingObservation(
        sequence=_sequence(events),
        trigger_calls=tuple(TimingProbe.calls),
        draw_body_before_draw=draw_body.seq < draw_fact.seq < draw_end.seq,
        turn_end_count=sum(1 for event in events if event.timing == TURN_END_EVENT),
        invariants_clean=state.invariant_violations() == [],
    )
    assert result.stop_reason == "max_phases"
    assert (
        _timing_violations(
            observation,
            expected_sequence=_expected_sequence(),
            expected_calls=_expected_calls(),
        )
        == set()
    ), observation
    assert len(state.hand(P1)) == 2


def test_turn_timing_counterfactual_mutations_fail_same_oracle() -> None:
    correct_seq = _expected_sequence()
    correct_calls = _expected_calls()
    valid = TurnTimingObservation(
        sequence=correct_seq,
        trigger_calls=correct_calls,
        draw_body_before_draw=True,
        turn_end_count=1,
        invariants_clean=True,
    )
    assert (
        _timing_violations(
            valid,
            expected_sequence=correct_seq,
            expected_calls=correct_calls,
        )
        == set()
    )

    swapped = list(correct_seq)
    swapped[0], swapped[1] = swapped[1], swapped[0]
    assert "TC1" in _timing_violations(
        replace(valid, sequence=tuple(swapped)),
        expected_sequence=correct_seq,
        expected_calls=correct_calls,
    )
    assert "TC2" in _timing_violations(
        replace(valid, trigger_calls=correct_calls[:-1]),
        expected_sequence=correct_seq,
        expected_calls=correct_calls,
    )
    assert "TC2" in _timing_violations(
        replace(valid, trigger_calls=(*correct_calls, (TURN_BEFORE_END_EVENT, 7))),
        expected_sequence=correct_seq,
        expected_calls=correct_calls,
    )
    assert "TC3" in _timing_violations(
        replace(valid, draw_body_before_draw=False),
        expected_sequence=correct_seq,
        expected_calls=correct_calls,
    )
    assert "TC4" in _timing_violations(
        replace(valid, turn_end_count=2),
        expected_sequence=correct_seq,
        expected_calls=correct_calls,
    )
    assert "TC5" in _timing_violations(
        replace(valid, invariants_clean=False),
        expected_sequence=correct_seq,
        expected_calls=correct_calls,
    )


def test_before_start_skip_suppresses_phase_timings_but_preserves_turn_boundaries() -> None:
    TimingProbe.calls = []
    runtime, _basic, recorder, _ids = _runtime(
        {},
        seats=(1, 2),
        triggers=_book(TimingProbe, DiscardSkipper),
    )
    state = runtime.state
    runtime.grant_skill(P1, PROBE_SKILL)
    runtime.grant_skill(P1, SKIP_SKILL)
    runtime.scheduler = TurnScheduler(
        TURN_PHASES,
        (P1, P2),
        lambda player: state.players[player].alive,
    )

    result = drive(runtime, run_game(runtime, max_phases=len(TURN_PHASES) - 1))

    events = _events(recorder)
    assert result.stop_reason == "max_phases"
    assert result.phases_played == len(TURN_PHASES) - 1
    assert any(event.timing == PHASE_SKIPPED_EVENT for event in events)
    assert not [
        event
        for event in events
        if event.timing in {PHASE_START_EVENT, PHASE_END_EVENT}
        and event.payload.get("phase") == DISCARD_PHASE
    ]
    observation = TurnTimingObservation(
        sequence=_sequence(events),
        trigger_calls=tuple(TimingProbe.calls),
        draw_body_before_draw=True,
        turn_end_count=sum(1 for event in events if event.timing == TURN_END_EVENT),
        invariants_clean=state.invariant_violations() == [],
    )
    assert (
        _timing_violations(
            observation,
            expected_sequence=_expected_sequence(before_start_skipped=frozenset({DISCARD_PHASE})),
            expected_calls=_expected_calls(),
        )
        == set()
    ), observation
    assert (
        sum(
            1
            for event in events
            if event.timing == PHASE_BEFORE_START_EVENT
            and event.payload.get("phase") == DISCARD_PHASE
            and event.actor == P1
        )
        == 1
    )


def test_early_departed_current_player_still_gets_turn_boundary_window_then_living_turn() -> None:
    TimingProbe.calls = []
    runtime, _basic, recorder, _ids = _runtime(
        {},
        seats=(1, 2, 3),
        triggers=_book(TimingProbe, PrepareDeparture),
    )
    state = runtime.state
    runtime.grant_skill(P1, PROBE_SKILL)
    runtime.grant_skill(P1, DEPART_SKILL)
    runtime.grant_skill(P2, PROBE_SKILL)
    runtime.scheduler = TurnScheduler(
        TURN_PHASES,
        (P1, P2, P3),
        lambda player: state.players[player].alive,
    )

    result = drive(runtime, run_game(runtime, max_phases=2))

    events = _events(recorder)
    assert result.stop_reason == "max_phases"
    assert not state.players[P1].alive
    early = next(event for event in events if event.timing == TURN_END_EVENT and event.actor == P1)
    assert early.payload["ended_early"] is True
    assert early.payload["phase"] == "prepare"
    p1_before_end = [
        int(event.payload["slot"])
        for event in events
        if event.timing == TURN_BEFORE_END_EVENT and event.actor == P1
    ]
    assert p1_before_end == list(TURN_BEFORE_END_SLOTS)
    assert not [
        event
        for event in events
        if event.timing in {PHASE_START_EVENT, PHASE_END_EVENT}
        and event.actor == P1
        and event.payload.get("phase") != "prepare"
    ]
    p2_after_start = [
        int(event.payload["slot"])
        for event in events
        if event.timing == TURN_AFTER_START_EVENT and event.actor == P2
    ]
    assert p2_after_start == list(TURN_AFTER_START_SLOTS)
    assert any(
        event.timing == PHASE_START_EVENT
        and event.actor == P2
        and event.payload.get("phase") == "prepare"
        for event in events
    )
    assert state.invariant_violations() == []


def test_draw_phase_subtimings_drive_real_reference_skills_at_the_right_slots() -> None:
    assert ZhangLiao.compile().skills[0].triggers[0].timing == DRAW_PHASE_START_SECOND_EVENT
    assert ZhouYu.compile().skills[0].triggers[0].timing == DRAW_PHASE_BODY_EVENT
    assert XuChu.compile().skills[0].triggers[0].timing == DRAW_PHASE_BODY_EVENT
    assert (
        SkillId("standard.tuxi"),
        SkillId("standard.yingzi"),
        SkillId("standard.luoyi"),
    ) == (TU_XI, YINGZI, LUOYI)


def test_full_loop_draw_subtimings_run_compiled_reference_skills() -> None:
    for general, skill, expected_draw in (
        (ZhouYu, YINGZI, 3),
        (XuChu, LUOYI, 1),
    ):
        runtime, _basic, recorder, _ids = _runtime(
            {},
            seats=(1, 2),
            triggers=_book(general),
        )
        state = runtime.state
        runtime.grant_skill(P1, skill)
        runtime.scheduler = TurnScheduler(
            TURN_PHASES,
            (P1, P2),
            lambda player, runtime_state=state: runtime_state.players[player].alive,
        )

        result = drive(runtime, run_game(runtime, max_phases=3))

        assert result.stop_reason == "max_phases"
        assert result.phases_played == 3
        assert len(state.hand(P1)) == expected_draw
        records = recorder.records
        phase_start = next(
            record
            for record in records
            if isinstance(record, EventRecord)
            and record.timing == PHASE_START_EVENT
            and record.actor == P1
            and record.payload.get("phase") == DRAW_PHASE
        )
        draw_body = next(
            record
            for record in records
            if isinstance(record, EventRecord)
            and record.timing == DRAW_PHASE_BODY_EVENT
            and record.actor == P1
        )
        committed = next(
            record
            for record in records
            if isinstance(record, InvocationRecord)
            and record.skill == skill
            and record.status == "committed"
        )
        drawn = next(
            record
            for record in records
            if isinstance(record, EventRecord)
            and record.timing == "cards_drawn"
            and record.actor == P1
        )
        phase_end = next(
            record
            for record in records
            if isinstance(record, EventRecord)
            and record.timing == PHASE_END_EVENT
            and record.actor == P1
            and record.payload.get("phase") == DRAW_PHASE
        )
        assert phase_start.seq < draw_body.seq < committed.seq < drawn.seq < phase_end.seq
        assert state.invariant_violations() == []


def test_departure_during_turn_start_slot_jumps_to_turn_end_before_once() -> None:
    runtime, _basic, recorder, _ids = _runtime(
        {},
        seats=(1, 2, 3),
        triggers=_book(StartDeparture, TimingProbe),
    )
    state = runtime.state
    runtime.grant_skill(P1, START_DEPART_SKILL)
    runtime.grant_skill(P2, PROBE_SKILL)
    runtime.scheduler = TurnScheduler(
        TURN_PHASES,
        (P1, P2, P3),
        lambda player: state.players[player].alive,
    )

    result = drive(runtime, run_game(runtime, max_phases=1))

    assert result.stop_reason == "max_phases"
    assert not state.players[P1].alive
    events = _events(recorder)
    p1_after_start = [
        int(event.payload["slot"])
        for event in events
        if event.timing == TURN_AFTER_START_EVENT and event.actor == P1
    ]
    p1_before_end = [
        int(event.payload["slot"])
        for event in events
        if event.timing == TURN_BEFORE_END_EVENT and event.actor == P1
    ]
    p1_phase_boundaries = [
        event.timing
        for event in events
        if event.timing in {PHASE_START_EVENT, PHASE_END_EVENT} and event.actor == P1
    ]
    p1_turn_ends = [
        event for event in events if event.timing == TURN_END_EVENT and event.actor == P1
    ]
    p2_after_start = [
        int(event.payload["slot"])
        for event in events
        if event.timing == TURN_AFTER_START_EVENT and event.actor == P2
    ]
    assert p1_after_start == [1]
    assert p1_before_end == list(TURN_BEFORE_END_SLOTS)
    assert p1_phase_boundaries == []
    assert len(p1_turn_ends) == 1
    assert p1_turn_ends[0].payload["ended_early"] is True
    assert p2_after_start == list(TURN_AFTER_START_SLOTS)
    assert p1_turn_ends[0].seq < next(
        event.seq
        for event in events
        if event.timing == TURN_AFTER_START_EVENT and event.actor == P2
    )
    assert state.invariant_violations() == []


def test_turn_end_before_slot_seven_expires_this_turn_effect_before_slot_seven_window() -> None:
    runtime, _basic, recorder, _ids = _runtime(
        {},
        seats=(1, 2),
        triggers=_book(TurnScopedProbe),
    )
    state = runtime.state
    runtime.grant_skill(P1, SCOPED_SKILL)
    runtime.scheduler = TurnScheduler(
        TURN_PHASES,
        (P1, P2),
        lambda player: state.players[player].alive,
    )

    result = drive(runtime, run_game(runtime, max_phases=len(TURN_PHASES)))

    assert result.stop_reason == "max_phases"
    records = recorder.records
    applied = next(
        record
        for record in records
        if isinstance(record, RuleEffectRecord)
        and str(SCOPED_SKILL) in record.source
        and record.action == "applied"
    )
    revoked = next(
        record
        for record in records
        if isinstance(record, RuleEffectRecord)
        and record.rule_effect_id == applied.rule_effect_id
        and record.action == "revoked"
    )
    slot_six = next(
        record
        for record in records
        if isinstance(record, EventRecord)
        and record.timing == TURN_BEFORE_END_EVENT
        and record.payload.get("slot") == 6
    )
    slot_seven = next(
        record
        for record in records
        if isinstance(record, EventRecord)
        and record.timing == TURN_BEFORE_END_EVENT
        and record.payload.get("slot") == 7
    )
    assert applied.seq < slot_six.seq < revoked.seq < slot_seven.seq
    assert state.invariant_violations() == []
