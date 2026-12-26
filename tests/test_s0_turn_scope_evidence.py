"""Independent checks of identity in-turn boundaries (sn115) and extra turns (sn113)."""

from __future__ import annotations

from typing import Any

import pytest

from generals.hua_tuo import JIJIU, HuaTuo
from sgs.contracts.ids import SkillId
from sgs.contracts.observation import Observation
from sgs.contracts.trace import StateRecord, apply_operations
from sgs.engine.scheduler import TurnScheduler
from sgs.rules.authoring import (
    PHASE_START,
    TURN_AFTER_START,
    TURN_BEFORE_END,
    TURN_END,
    BoundPlayer,
    General,
    Skill,
)
from sgs.rules.standard_military.loop import run_game
from sgs.rules.standard_military.observation import build_production_observation
from tests.helpers import drive
from tests.test_s0_turn_timing_catalog_evidence import P1, P2, P3, _book, _events
from tests.test_standard_military_basic_rules import _runtime

HIT = SkillId("test.turn-scope/hit")
INSERT = SkillId("test.turn-scope/extra")


def _boundary_skill(pattern: Any, slot: int | None, active: bool) -> type[General]:
    class Strike(General):
        id = "test.turn-scope"
        name = "时点探针"
        faction = "test"
        max_health = 4
        hit = Skill("试伤", id=HIT)

        @hit.trigger(
            pattern.where(
                lambda owner, event: event.actor == owner.id and event.payload.get("slot") == slot
            )
        )
        async def cause_dying(self: BoundPlayer, event: Any) -> None:
            assert self.is_current_player() and self.in_own_turn() is active
            victim = next(p for p in self.players if p.id == P2)
            assert not victim.in_own_turn()
            await self.commit_skill()
            await self.damage(victim, 1)

    return Strike


@pytest.mark.parametrize(
    ("pattern", "slot", "active"),
    [
        (TURN_AFTER_START, 1, False),
        (TURN_AFTER_START, 5, False),
        (TURN_AFTER_START, 6, True),
        (TURN_AFTER_START, 9, True),
        (PHASE_START, None, True),
        (TURN_BEFORE_END, 1, True),
        (TURN_BEFORE_END, 6, True),
        (TURN_BEFORE_END, 7, False),
        (TURN_END, None, False),
    ],
)
def test_jijiu_in_nested_dying_uses_skill_window_not_seat_anchor(
    pattern: Any, slot: int | None, active: bool
) -> None:
    # P1 owns both the intervention and the actual compiled rescue conversion.
    # No Peach or alternative rescuer is present. The turn has one prepare phase.
    runtime, _, recorder, ids = _runtime(
        {1: ("无中生有",)},
        seats=(1, 2, 3),
        triggers=_book(_boundary_skill(pattern, slot, active), HuaTuo),
    )
    runtime.scheduler = TurnScheduler(
        ("prepare",), (P1, P2, P3), lambda p: runtime.state.players[p].alive
    )
    runtime.state.players[P2].health = 1
    runtime.grant_skill(P1, HIT)
    runtime.grant_skill(P1, JIJIU)
    observed: list[Observation] = []

    def project(game: Any, player: Any) -> Observation:
        observation = build_production_observation(game, player)
        observed.append(observation)
        return observation

    runtime.observer = project
    initial = runtime.state.snapshot()
    start = len(recorder.records)
    result = drive(runtime, run_game(runtime, max_phases=1))
    assert result.turns_started == 1
    assert runtime.state.players[P2].alive is not active
    assert runtime.state.players[P2].health == int(not active)
    commits = [
        e for e in _events(recorder) if e.timing == "card_committed" and e.source_skill == JIJIU
    ]
    if active:
        assert not commits and runtime.state.hand(P1) == tuple(ids[1])
    else:
        assert not runtime.state.hand(P1) and len(commits) == 1
        assert commits[0].payload["materials"] == list(ids[1])
        assert commits[0].payload["name"] == "桃" and commits[0].payload["virtual"] is True
        assert any(
            o.observer == P1 and o.active_player == P1 and o.turn_scope_active is False
            for o in observed
        )

    state = initial
    changes = []
    for record in recorder.records[start:]:
        if isinstance(record, StateRecord):
            before = state["turn_scope_active"]
            apply_operations(state, record.operations)
            if state["turn_scope_active"] != before:
                changes.append(state["turn_scope_active"])
    assert state == runtime.state.snapshot() and changes == [True, False]
    assert runtime.phase_instance == 1


class TwoInsertions(General):
    id = "test.extra"
    name = "额外回合探针"
    faction = "test"
    max_health = 4
    insert = Skill("插入", id=INSERT)

    @insert.trigger(
        TURN_END.where(lambda owner, event: event.actor == owner.id and owner.turn_number == 1)
    )
    async def insert_twice(self: BoundPlayer, event: Any) -> None:
        await self.commit_skill()
        for seat in (P2, P3):
            await self.schedule_extra_turn(next(p for p in self.players if p.id == seat))


def test_latest_extra_turn_precedes_earlier_grants_without_advancing_round() -> None:
    runtime, _, recorder, _ = _runtime({}, seats=(1, 2, 3), triggers=_book(TwoInsertions))
    runtime.grant_skill(P1, INSERT)
    runtime.scheduler = TurnScheduler(("prepare",), (P1, P2, P3), lambda _: True)
    result = drive(runtime, run_game(runtime, max_phases=6))
    assert (result.turns_started, result.phases_played) == (6, 6)
    assert runtime.scheduler.turns_started == [
        (1, P1, 1, False),
        (2, P3, 1, True),
        (3, P2, 1, True),
        (4, P2, 1, False),
        (5, P3, 1, False),
        (6, P1, 2, False),
    ]
    assert [e.actor for e in _events(recorder) if e.timing == "turn.end"] == [
        P1,
        P3,
        P2,
        P2,
        P3,
        P1,
    ]
