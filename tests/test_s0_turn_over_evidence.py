"""Identity sn115 A.6 slot 5, sn113 termination and sn118 change-of-status checks."""

from __future__ import annotations

from typing import Any

import pytest

from sgs.contracts.ids import SkillId
from sgs.contracts.trace import RuleEffectRecord
from sgs.engine.scheduler import TurnScheduler
from sgs.rules.authoring import (
    GENERAL_TURNED_OVER,
    TURN_AFTER_START,
    TURN_BEFORE_END,
    TURN_END,
    BoundPlayer,
    General,
    Skill,
)
from sgs.rules.domain import RuleEffectUntil, RuleViolation
from sgs.rules.domain.actions import TurnOver
from sgs.rules.domain.context_profiles import wrap_runtime_context
from sgs.rules.domain.marks import add_mark, set_mark
from sgs.rules.sdk import ModifierOp, ModifierSpec
from sgs.rules.standard_military.loop import run_game
from sgs.rules.standard_military.observation import build_production_observation
from sgs.rules.standard_military.phases import TURN_PHASES
from tests.helpers import drive
from tests.test_s0_turn_timing_catalog_evidence import (
    P1,
    P2,
    P3,
    PROBE_SKILL,
    TimingProbe,
    _book,
    _events,
)
from tests.test_standard_military_basic_rules import _runtime

FLIP = SkillId("test.orientation/flip")
RESTORE = SkillId("test.orientation/restore")


class FlipBeforeBoundary(General):
    id = "test.orientation"
    name = "翻面探针"
    faction = "test"
    max_health = 4
    flip = Skill("翻转", id=FLIP)
    restore = Skill("复位", id=RESTORE)

    @flip.trigger(
        TURN_AFTER_START.where(
            lambda owner, event: event.actor == owner.id and event.payload["slot"] == 4
        )
    )
    async def flip_at_four(self: BoundPlayer, event: Any) -> None:
        await self.commit_skill()
        await self.apply_rule_effect(
            ModifierSpec(
                key="draw_count",
                layer=0,
                priority=0,
                op=ModifierOp.ADD,
                value=1,
                reason="本回合摸牌增加",
            ),
            until=RuleEffectUntil(TURN_BEFORE_END.timing, subject=self.id),
        )
        await self.grant_skill(PROBE_SKILL, until=RuleEffectUntil(TURN_END.timing, subject=self.id))
        assert not self.turned_over
        for operation in (set_mark, add_mark):
            with pytest.raises(RuleViolation, match="use turn_over"):
                operation(self, "turned_over", 1, namespace="general")
        await self.turn_over()
        assert self.turned_over

    @restore.trigger(
        GENERAL_TURNED_OVER.where(
            lambda owner, event: event.actor == owner.id and owner.turned_over
        )
    )
    async def flip_again(self: BoundPlayer, event: Any) -> None:
        assert event.payload["turned_over"]
        await self.commit_skill()
        await self.turn_over()


def _game(*, skills: bool = False):
    runtime, _, recorder, _ = _runtime(
        {1: ("闪",)},
        seats=(1, 2, 3),
        triggers=_book(FlipBeforeBoundary, TimingProbe) if skills else None,
    )
    runtime.scheduler = TurnScheduler(
        TURN_PHASES, (P1, P2, P3), lambda p: runtime.state.players[p].alive
    )
    return runtime, recorder


def test_identity_turn_terminates_after_restoration_even_without_slot_listeners() -> None:
    runtime, recorder = _game()
    context = wrap_runtime_context(runtime)
    action = TurnOver(P1).bind(context)
    assert action.available() and not context.is_turned_over(P1)
    drive(runtime, action)
    assert context.is_turned_over(P1)
    for player in (P1, P2, P3):
        own, other, _ = build_production_observation(runtime, player).players
        assert own.turned_over and not other.turned_over
        assert (own.hand is not None) == (player == P1)
    result = drive(runtime, run_game(runtime, max_phases=1))
    assert (result.phases_played, result.turns_started) == (1, 2)
    assert runtime.scheduler.turns_started == [(1, P1, 1, False), (2, P2, 1, False)]
    assert not runtime.scheduler.skipped and not runtime.scheduler.has_pending_phase_for_turn(1)
    assert not context.is_turned_over(P1)
    assert not build_production_observation(runtime, P2).players[0].turned_over
    events = _events(recorder)
    trace = [(e.timing, e.payload.get("slot")) for e in events if e.actor == P1]
    assert trace == [
        ("general.turned_over", None),
        ("turn.after_start", 5),
        ("general.turned_over", None),
    ]
    assert [e.payload for e in events if e.timing == "general.turned_over"] == [
        {"player": 1, "turned_over": True, "terminating_turn": None},
        {"player": 1, "turned_over": False, "terminating_turn": 1},
    ]
    assert not runtime.state.invariant_violations()


def test_flip_during_slot_four_retires_both_scopes_without_end_or_skip_events() -> None:
    runtime, recorder = _game(skills=True)
    runtime.grant_skill(P1, FLIP)
    result = drive(runtime, run_game(runtime, max_phases=1))
    assert result.turns_started == 2
    events = _events(recorder)
    assert [
        e.payload["slot"] for e in events if e.actor == P1 and e.timing == "turn.after_start"
    ] == list(range(1, 6))
    assert not any(
        e.actor == P1 and e.timing.startswith(("turn.before_end", "turn.end", "phase."))
        for e in events
    )
    assert [e.actor for e in events if e.timing == "phase.start"] == [P2]
    down, up = [e for e in events if e.timing == "general.turned_over"]
    assert down.source_skill == FLIP and down.invocation_id is not None
    assert up.source_skill is None and up.invocation_id is None
    assert down.payload["turned_over"] and not up.payload["turned_over"]
    assert all(g.skill != PROBE_SKILL for g in runtime.state.players[P1].skills)
    effects = [r for r in recorder.records if isinstance(r, RuleEffectRecord)]
    assert [r.action for r in effects] == ["applied", "applied", "revoked", "revoked"]
    assert [r.rule_effect_id for r in effects[:2]] == [r.rule_effect_id for r in effects[2:]]
    assert up.seq < effects[2].seq < effects[3].seq
    assert not runtime.state.invariant_violations()


def test_nested_flip_before_slot_five_rechecks_actual_state() -> None:
    runtime, recorder = _game(skills=True)
    runtime.grant_skill(P1, RESTORE)
    context = wrap_runtime_context(runtime)
    drive(runtime, TurnOver(P1).execute(context))
    assert not context.is_turned_over(P1)
    # Dispatch records close inner-first. The stable ids identify the parent.
    down, up = sorted(
        (e for e in _events(recorder) if e.timing == "general.turned_over"), key=lambda e: e.seq
    )
    assert up.parent == down.id and up.source_skill == RESTORE
    assert up.payload["terminating_turn"] is None
    result = drive(runtime, run_game(runtime, max_phases=1))
    assert result.turns_started == 1 and runtime.state.current_player == P1
    assert not TurnOver(P1, terminating_turn=1).available(context)
    with pytest.raises(RuleViolation, match="current face-down"):
        drive(runtime, TurnOver(P1, terminating_turn=1).execute(context))


def test_restoration_terminates_only_the_current_extra_turn() -> None:
    runtime, recorder = _game(skills=True)
    runtime.grant_skill(P3, PROBE_SKILL)
    context = wrap_runtime_context(runtime)
    drive(runtime, TurnOver(P2).execute(context))
    runtime.scheduler.insert_extra_turn(P2)
    runtime.scheduler.insert_extra_turn(P3)
    result = drive(runtime, run_game(runtime, max_phases=6))
    assert result.turns_started == 2 and result.phases_played == 6
    assert runtime.scheduler.turns_started == [(1, P2, 0, True), (2, P3, 0, True)]
    assert not context.is_turned_over(P2)
    events = _events(recorder)
    assert [e.payload["slot"] for e in events if e.timing == "turn.after_start"] == [
        *range(1, 6),
        *range(1, 10),
    ]
    assert [e.actor for e in events if e.timing == "turn.end"] == [P3]
    assert [e.actor for e in events if e.timing == "phase.start"] == [P3] * 6
    assert runtime.scheduler.next_phase().player == P1
    assert not runtime.state.invariant_violations()


def test_cancel_pending_phases_discards_scheduled_skips_but_preserves_extra_turns() -> None:
    schedule = TurnScheduler(TURN_PHASES, (P1, P2), lambda _: True)
    first = schedule.next_phase()
    assert first is not None and first.player == P1
    schedule.insert_extra_turn(P1)
    schedule.insert_extra_phases(P2, ("play",), round_number=first.round_number)
    schedule.schedule_turn_phase_skip(P1, "judge", "unreached")
    schedule.begin_before_start(first)
    with pytest.raises(RuntimeError):
        schedule.terminate_current_turn(first)
    schedule.end_before_start()
    schedule.terminate_current_turn(first)
    assert schedule.current is None and not schedule.has_pending_phase_for_turn(first.turn_id)
    extra = schedule.next_phase()
    assert extra is not None and extra.player == P1 and extra.extra
    with pytest.raises(RuntimeError):
        schedule.terminate_current_turn(first)
    assert schedule.current == extra and schedule.has_pending_phase_for_turn(extra.turn_id)
    assert schedule.skipped == []


def test_unavailable_after_death_and_saved_action_revalidates_before_mutation() -> None:
    runtime, recorder = _game()
    action = TurnOver(P1).bind(wrap_runtime_context(runtime))
    assert action.available()
    runtime.state.players[P1].alive = False
    assert not action.available()
    with pytest.raises(RuleViolation, match="living character"):
        drive(runtime, action)
    assert not runtime.state.marks and not _events(recorder)
