"""Production checks for the user-authored Guo Jia draft."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from experiments.original_designs.guo_jia import (
    _EXTRA_TURN_ROUND_COUNTER,
    SHENG_LUN,
    YI_JI,
)
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, InvocationRecord
from sgs.engine.state import SkillGrant
from sgs.rules.domain import RuleViolation
from sgs.rules.sdk import RuleBook
from sgs.rules.sdk.loader import ExtensionLoader
from sgs.rules.standard_military.actions import (
    UseActive,
    execute_play_action,
    generate_play_actions,
)
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
ROOT = Path(__file__).resolve().parents[1]
GUO_JIA_SOURCE = ROOT / "experiments" / "original_designs" / "guo_jia.py"


def _book() -> RuleBook:
    return RuleBook(ExtensionLoader().load_paths([GUO_JIA_SOURCE]))


def _has_skill(state: Any, player: PlayerId, skill: Any) -> bool:
    return any(grant.skill == skill for grant in state.players[player].skills)


def _accept_and_choose_first(
    _observation: Observation,
    _request: DecisionRequest,
    choice: ChoiceView,
) -> Selection:
    if choice.kind == "options":
        return pick(choice.options[0].handle)
    if choice.kind == "subset":
        return Selection("list", items=(pick(choice.options[0].handle),))
    if choice.kind == "optional":
        child = choice.children[0]
        return Selection(
            "some",
            items=(Selection("list", items=(pick(child.options[0].handle),)),),
        )
    raise AssertionError(f"unexpected choice kind {choice.kind}")


def _cancel(
    _observation: Observation,
    _request: DecisionRequest,
    choice: ChoiceView,
) -> Selection:
    assert choice.kind == "optional"
    return Selection("none")


def _decline(_observation: Observation, _request: DecisionRequest, choice: ChoiceView) -> Selection:
    assert choice.kind == "options"
    return pick(choice.options[-1].handle)


def _yi_ji_action(rules: Any, player: PlayerId) -> UseActive | None:
    matches = [
        action
        for action in generate_play_actions(rules, player).iter_actions()
        if isinstance(action, UseActive) and action.skill == YI_JI
    ]
    assert len(matches) <= 1
    return matches[0] if matches else None


def _dispatch_end(
    runtime: Any,
    *,
    actor: PlayerId,
    round_number: int,
    phase_id: int = 1,
) -> Any:
    runtime.set_phase_context(round_number, actor, "end")
    return drive(
        runtime,
        runtime.dispatch(
            "turn.end",
            actor=actor,
            targets=(actor,),
            summary="测试：回合结束",
            payload={
                "player": int(actor),
                "phase": "end",
                "turn": round_number,
                "round": round_number,
                "phase_id": phase_id,
                "ended_early": False,
            },
        ),
    )


def test_yi_ji_bestows_permanent_sheng_lun_and_reduces_owner_max_health() -> None:
    runtime, rules, recorder, _ids = _runtime(
        {1: (), 2: (), 3: ()},
        seats=(1, 2, 3),
        policies={P1: ScriptedPolicy(_accept_and_choose_first)},
        triggers=_book(),
    )
    state = runtime.state
    state.players[P1].skills.extend((SkillGrant(1, SHENG_LUN), SkillGrant(2, YI_JI)))
    before_max = state.players[P1].max_health
    enter_play(runtime, 1, 1)

    first = _yi_ji_action(rules, P1)
    assert first is not None
    drive(runtime, execute_play_action(rules, P1, first))

    assert _has_skill(state, P2, SHENG_LUN)
    assert state.players[P1].max_health == before_max - 1
    invocations = [
        record.status
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == YI_JI
    ]
    assert invocations == ["committed", "started", "completed"]

    second = _yi_ji_action(rules, P1)
    assert second is not None
    drive(runtime, execute_play_action(rules, P1, second))

    assert _has_skill(state, P3, SHENG_LUN)
    assert state.players[P1].max_health == before_max - 2
    assert _yi_ji_action(rules, P1) is None
    runtime.set_phase_context(2, P2, "play")
    assert _has_skill(state, P2, SHENG_LUN) and _has_skill(state, P3, SHENG_LUN)
    assert state.invariant_violations() == []
    decisions = [
        record
        for record in recorder.records
        if isinstance(record, DecisionRecord) and record.source_skill == YI_JI
    ]
    assert len(decisions) == 2 and all(record.accepted for record in decisions)


def test_yi_ji_at_one_max_health_grants_then_enters_direct_death() -> None:
    runtime, rules, recorder, _ids = _runtime(
        {1: (), 2: ()},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(_accept_and_choose_first)},
        triggers=_book(),
    )
    state = runtime.state
    state.players[P1].skills.extend((SkillGrant(1, SHENG_LUN), SkillGrant(2, YI_JI)))
    state.players[P1].max_health = 1
    state.players[P1].health = 1
    enter_play(runtime, 1, 1)

    action = _yi_ji_action(rules, P1)
    assert action is not None
    drive(runtime, execute_play_action(rules, P1, action))

    assert _has_skill(state, P2, SHENG_LUN)
    assert not state.players[P1].alive
    assert (state.players[P1].health, state.players[P1].max_health) == (0, 0)
    assert not any(
        record.kind == "event" and record.timing == "dying.enter" for record in recorder.records
    )
    deaths = [
        record for record in recorder.records if record.kind == "event" and record.timing == "death"
    ]
    assert len(deaths) == 1
    assert deaths[0].targets == (P1,)
    statuses = [
        record.status
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == YI_JI
    ]
    assert statuses == ["committed", "started", "completed"]
    with pytest.raises(RuleViolation, match="entered play phase"):
        _yi_ji_action(rules, P1)


def test_yi_ji_active_cancel_records_declined_without_grant_or_cost() -> None:
    runtime, rules, recorder, _ids = _runtime(
        {1: (), 2: ()},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(_cancel)},
        triggers=_book(),
    )
    state = runtime.state
    state.players[P1].skills.extend((SkillGrant(1, SHENG_LUN), SkillGrant(2, YI_JI)))
    before = state.snapshot()
    enter_play(runtime, 1, 1)
    action = _yi_ji_action(rules, P1)
    assert action is not None
    before_action = state.snapshot()

    drive(runtime, execute_play_action(rules, P1, action))

    assert state.snapshot() == before_action
    assert not _has_skill(state, P2, SHENG_LUN)
    assert before["players"]["1"]["max_health"] == state.players[P1].max_health
    statuses = [
        record.status
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == YI_JI
    ]
    assert statuses == ["declined"]


def test_yi_ji_extra_turn_is_once_per_round_and_queues_a_real_scheduler_turn() -> None:
    runtime, _rules, recorder, _ids = _runtime(
        {1: (), 2: (), 3: ()},
        seats=(1, 2, 3),
        policies={P1: ScriptedPolicy(_accept_and_choose_first)},
        triggers=_book(),
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, YI_JI))
    state.players[P2].skills.append(SkillGrant(2, SHENG_LUN))
    first_job = runtime.scheduler.next_phase()
    assert first_job is not None
    round_number = runtime.scheduler.round_number

    _dispatch_end(runtime, actor=first_job.player, round_number=round_number)

    invocations = [
        record.status
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == YI_JI
    ]
    assert invocations == ["opportunity", "started", "committed", "completed"]
    assert state.counters[(P1, 1, _EXTRA_TURN_ROUND_COUNTER)] == round_number + 1
    extra_job = None
    for _ in range(16):
        job = runtime.scheduler.next_phase()
        assert job is not None
        if job.extra:
            extra_job = job
            break
    assert extra_job is not None
    assert extra_job.player == P2 and extra_job.round_number == round_number
    assert any(
        player == P2 and extra
        for _turn_id, player, _job_round, extra in runtime.scheduler.turns_started
    )

    _dispatch_end(runtime, actor=first_job.player, round_number=round_number, phase_id=2)

    assert (
        len(
            [
                record
                for record in recorder.records
                if isinstance(record, InvocationRecord) and record.skill == YI_JI
            ]
        )
        == 4
    )

    for _ in range(24):
        job = runtime.scheduler.next_phase()
        assert job is not None
        if not job.extra and job.player == P2:
            break
    else:
        raise AssertionError("P2's normal turn did not start")
    assert job.round_number == round_number
    _dispatch_end(runtime, actor=P2, round_number=round_number, phase_id=2)
    assert (
        len(
            [
                record
                for record in recorder.records
                if isinstance(record, InvocationRecord) and record.skill == YI_JI
            ]
        )
        == 4
    )

    for _ in range(24):
        assert runtime.scheduler.next_phase() is not None
        if runtime.scheduler.round_number > round_number:
            break
    next_round = runtime.scheduler.round_number
    assert next_round > round_number
    _dispatch_end(runtime, actor=P1, round_number=next_round, phase_id=3)

    statuses = [
        record.status
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == YI_JI
    ]
    assert statuses == [
        "opportunity",
        "started",
        "committed",
        "completed",
        "opportunity",
        "started",
        "committed",
        "completed",
    ]
    assert state.counters[(P1, 1, _EXTRA_TURN_ROUND_COUNTER)] == next_round + 1
    assert state.invariant_violations() == []


def test_yi_ji_extra_turn_decline_and_dead_target_do_not_queue_or_mutate() -> None:
    runtime, _rules, recorder, _ids = _runtime(
        {1: (), 2: ()},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(_decline)},
        triggers=_book(),
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, YI_JI))
    state.players[P2].skills.append(SkillGrant(2, SHENG_LUN))
    first_job = runtime.scheduler.next_phase()
    assert first_job is not None

    _dispatch_end(runtime, actor=first_job.player, round_number=runtime.scheduler.round_number)

    statuses = [
        record.status
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == YI_JI
    ]
    assert statuses == ["opportunity", "started", "declined", "completed"]
    assert (P1, 1, _EXTRA_TURN_ROUND_COUNTER) not in state.counters
    next_job = runtime.scheduler.next_phase()
    assert next_job is not None
    assert not next_job.extra and next_job.player == P2

    dead_runtime, _rules, _recorder, _ids = _runtime({1: (), 2: ()}, seats=(1, 2))
    dead_runtime.state.players[P2].alive = False
    with pytest.raises(RuleViolation, match="living player"):
        drive(dead_runtime, dead_runtime.insert_extra_turn_effect(P2))


def test_guo_jia_extension_registers_permanent_grantable_sheng_lun_definition() -> None:
    book = _book()
    definition = book.definition(SHENG_LUN)
    assert definition.display_name == "胜论"
    assert [type(capability).__name__ for capability in definition.capabilities] == [
        "ModifierSpec",
        "ViewAsCapability",
    ]
    assert "每种牌名" in definition.description
