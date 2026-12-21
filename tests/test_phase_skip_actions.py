"""Shared before-start phase skipping and scoped card-use history queries."""

from __future__ import annotations

from typing import Any

import pytest

from generals.lv_meng import KE_JI, LvMeng
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import EventRecord
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import SkillGrant
from sgs.rules.domain import (
    PHASE_BEFORE_START,
    PHASE_START,
    BoundPlayer,
    PlayerRef,
    ReadOnlySkillContext,
    RuleContext,
    RuleViolation,
    SkipCurrentPhase,
)
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, General, RuleBook, Skill
from sgs.rules.standard_military.loop import PHASE_SKIPPED_EVENT, run_game
from sgs.rules.standard_military.phases import DISCARD_PHASE, TURN_PHASES
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_s0_reference_general_evidence import _book
from tests.test_standard_military_basic_rules import _runtime

P1, P2 = PlayerId(1), PlayerId(2)
NON_OWNER = SkillId("test.phase-skip/non-owner")
LATE_SKIP = SkillId("test.phase-skip/late")


def _other_discard_before_start(owner: BoundPlayer, event: Any) -> bool:
    payload = getattr(event, "payload", {})
    return bool(
        isinstance(payload, dict)
        and payload.get("phase") == DISCARD_PHASE
        and payload.get("player") != int(owner.id)
    )


class _NonOwnerSkipper(General):
    id = "test.phase_skip.non_owner"
    name = "non-owner-skipper"
    faction = "test"
    max_health = 4

    skip = Skill("越权跳阶段", id=NON_OWNER)

    @skip.trigger(PHASE_BEFORE_START.where(_other_discard_before_start))
    async def try_skip(self: BoundPlayer, _event: Any) -> None:
        await self.commit_skill()
        await self.skip_current_phase(message="probe non-owner skip")


def _owner_discard_start(owner: BoundPlayer, event: Any) -> bool:
    payload = getattr(event, "payload", {})
    return bool(
        isinstance(payload, dict)
        and payload.get("phase") == DISCARD_PHASE
        and payload.get("player") == int(owner.id)
    )


class _LateSkipper(General):
    id = "test.phase_skip.late"
    name = "late-skipper"
    faction = "test"
    max_health = 4

    skip = Skill("迟到跳阶段", id=LATE_SKIP)

    @skip.trigger(PHASE_START.where(_owner_discard_start))
    async def too_late(self: BoundPlayer, _event: Any) -> None:
        await self.commit_skill()
        await self.skip_current_phase(message="probe late skip")


def _registry_book(*generals: type[General]) -> RuleBook:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.phase-skip-actions",
            version="1",
            generals=generals,
        ),
        digest="d" * 64,
    )
    return RuleBook(registry.resolve())


def _quiet_policy() -> ScriptedPolicy:
    def chooser(_observation: Any, _request: Any, view: Any) -> Any:
        from sgs.contracts.choice import Selection, pick

        if view.kind == "optional":
            return Selection("none")
        if view.kind in {"options", "subset"}:
            return pick(view.options[0].handle)
        return Selection("none")

    return ScriptedPolicy(chooser)


def test_skip_current_phase_action_fails_closed_outside_skill_scope() -> None:
    runtime, _basic, _recorder, _ids = _runtime(
        {1: (), 2: ()},
        seats=(1, 2),
        triggers=_book(LvMeng),
    )
    before = runtime.state.snapshot()
    with pytest.raises(RuleViolation, match="inside a skill invocation"):
        drive(
            runtime,
            SkipCurrentPhase(actor=P1, reason="probe root skip").execute(RuleContext(runtime)),
        )
    assert runtime.state.snapshot() == before


def test_non_owner_skill_cannot_skip_another_players_phase() -> None:
    runtime, _basic, recorder, _ids = _runtime(
        {1: (), 2: ()},
        seats=(2, 1),
        policies={P1: _quiet_policy(), P2: _quiet_policy()},
        triggers=_registry_book(_NonOwnerSkipper),
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, NON_OWNER))
    runtime.scheduler = TurnScheduler(
        TURN_PHASES,
        (P2, P1),
        lambda player: state.players[player].alive,
    )
    with pytest.raises(RuleViolation, match="only the phase owner"):
        drive(runtime, run_game(runtime, max_phases=6))
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    assert not [event for event in events if event.timing == PHASE_SKIPPED_EVENT]
    assert runtime.scheduler.current is not None
    assert runtime.scheduler.current.player == P2
    assert runtime.scheduler.current.phase == DISCARD_PHASE
    assert state.invariant_violations() == []


def test_phase_cannot_be_skipped_from_a_later_phase_start_window() -> None:
    runtime, _basic, recorder, _ids = _runtime(
        {1: (), 2: ()},
        seats=(1, 2),
        policies={P1: _quiet_policy(), P2: _quiet_policy()},
        triggers=_registry_book(_LateSkipper),
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, LATE_SKIP))
    runtime.scheduler = TurnScheduler(
        TURN_PHASES,
        (P1, P2),
        lambda player: state.players[player].alive,
    )
    with pytest.raises(RuleViolation, match="during its before-start window"):
        drive(runtime, run_game(runtime, max_phases=6))
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    assert not [event for event in events if event.timing == PHASE_SKIPPED_EVENT]
    assert state.invariant_violations() == []


def test_card_use_history_query_is_scoped_read_only_and_grant_independent() -> None:
    runtime, basic, _recorder, hand_ids = _runtime(
        {1: ("杀", "火杀"), 2: ("杀",)},
        seats=(1, 2),
        policies={P1: _quiet_policy(), P2: _quiet_policy()},
        triggers=_book(LvMeng),
    )
    state = runtime.state
    state.players[P1].skills.extend((SkillGrant(1, KE_JI), SkillGrant(2, KE_JI)))
    state.players[P2].skills.append(SkillGrant(3, KE_JI))
    enter_play(runtime, 1, 1)
    drive(runtime, basic.use_slash(P1, hand_ids[1][0], P2))
    uses = basic.context.card_uses.uses_in_phase(
        player=P1,
        turn_number=1,
        phase="play",
        names=("杀", "火杀", "雷杀"),
    )
    assert len(uses) == 1
    assert uses[0].logical.name == "杀"
    assert state.invariant_violations() == []

    before = state.snapshot()
    first = BoundPlayer(
        PlayerRef(P1),
        ReadOnlySkillContext(
            state,
            owner=P1,
            skill=KE_JI,
            instance=1,
            runtime=runtime,
        ),
    )
    assert first.used_or_played_in_phase("杀", phase="play")
    assert first.used_or_played_in_phase(("火杀", "杀"), phase="play")
    assert not first.used_or_played_in_phase("杀", phase="discard")
    second = BoundPlayer(
        PlayerRef(P1),
        ReadOnlySkillContext(
            state,
            owner=P1,
            skill=KE_JI,
            instance=2,
            runtime=runtime,
        ),
    )
    assert second.used_or_played_in_phase("杀", phase="play")
    assert not BoundPlayer(
        PlayerRef(P2),
        ReadOnlySkillContext(
            state,
            owner=P2,
            skill=KE_JI,
            instance=3,
            runtime=runtime,
        ),
    ).used_or_played_in_phase("杀", phase="play")
    assert state.snapshot() == before

    runtime.set_phase_context(2, P1, "play")
    assert not first.used_or_played_in_phase("杀", phase="play")

    without_runtime = BoundPlayer(
        PlayerRef(P1),
        ReadOnlySkillContext(state, owner=P1, skill=KE_JI, instance=1),
    )
    with pytest.raises(RuleViolation, match="runtime-backed"):
        without_runtime.used_or_played_in_phase("杀", phase="play")
