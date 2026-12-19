"""Production checks for the user-authored Dong Zhuo draft."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from experiments.original_designs.dong_zhuo import (
    BAO_XI,
    BENG_HUAI,
    JIAN_JI,
    RU_JING,
)
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, InvocationRecord
from sgs.engine.state import SkillGrant
from sgs.rules.domain import RuleViolation
from sgs.rules.sdk import RuleBook
from sgs.rules.sdk.loader import ExtensionLoader
from sgs.rules.standard_military.basic import EVADE, SLASH, BasicUseStatus
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _accept_first, _runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
ROOT = Path(__file__).resolve().parents[1]
DONG_ZHUO_SOURCE = ROOT / "experiments" / "original_designs" / "dong_zhuo.py"


def _book() -> RuleBook:
    return RuleBook(ExtensionLoader().load_paths([DONG_ZHUO_SOURCE]))


def _dispatch_phase(
    runtime: Any,
    player: PlayerId,
    phase: str,
    *,
    phase_id: int = 1,
) -> Any:
    event = "phase.end" if phase == "end" else "phase.start"
    return drive(
        runtime,
        runtime.dispatch(
            event,
            actor=player,
            targets=(player,),
            summary=f"测试：{player} {phase}",
            payload={
                "player": int(player),
                "phase": phase,
                "turn": 1,
                "phase_id": phase_id,
            },
        ),
    )


def _choose_second(
    _observation: Observation,
    _request: DecisionRequest,
    choice: ChoiceView,
) -> Selection:
    assert choice.kind == "options"
    return pick(choice.options[1].handle)


def _decline(
    _observation: Observation,
    _request: DecisionRequest,
    choice: ChoiceView,
) -> Selection:
    assert choice.kind == "options"
    return pick(choice.options[-1].handle)


def test_ru_jing_awakens_only_when_uniquely_highest_draws_to_max_and_gains_skills() -> None:
    runtime, _rules, recorder, _ids = _runtime(
        {1: (SLASH,), 2: ()},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(_accept_first)},
        triggers=_book(),
    )
    state = runtime.state
    state.players[P1].max_health = 4
    state.players[P1].health = 4
    state.players[P2].max_health = 3
    state.players[P2].health = 3
    state.players[P1].skills.extend((SkillGrant(1, BAO_XI), SkillGrant(2, RU_JING)))

    _dispatch_phase(runtime, P1, "prepare")

    assert len(state.hand(P1)) == 4
    skills = [grant.skill for grant in state.players[P1].skills]
    assert BAO_XI not in skills
    assert RU_JING in skills and BENG_HUAI in skills and JIAN_JI in skills
    assert state.counters[(P1, 2, "awakened")] == 1
    statuses_before = [
        record.status
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == RU_JING
    ]
    assert statuses_before == ["opportunity", "started", "committed", "completed"]

    _dispatch_phase(runtime, P1, "prepare", phase_id=2)

    assert len(state.hand(P1)) == 4
    statuses_after = [
        record.status
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == RU_JING
    ]
    assert statuses_after == statuses_before
    assert state.invariant_violations() == []


def test_ru_jing_does_not_offer_when_max_health_tied_or_declined() -> None:
    runtime, _rules, recorder, _ids = _runtime(
        {1: (), 2: ()},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(_decline)},
        triggers=_book(),
    )
    state = runtime.state
    state.players[P1].max_health = 4
    state.players[P1].health = 4
    state.players[P2].max_health = 4
    state.players[P2].health = 4
    state.players[P1].skills.extend((SkillGrant(1, BAO_XI), SkillGrant(2, RU_JING)))

    _dispatch_phase(runtime, P1, "prepare")

    assert not [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == RU_JING
    ]
    assert len(state.hand(P1)) == 0

    state.players[P2].max_health = 3
    _dispatch_phase(runtime, P1, "prepare", phase_id=2)

    statuses = [
        record.status
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == RU_JING
    ]
    assert statuses == ["opportunity", "started", "declined", "completed"]
    assert [grant.skill for grant in state.players[P1].skills] == [BAO_XI, RU_JING]
    assert len(state.hand(P1)) == 0


def test_beng_huai_mandatory_choice_loses_health_or_reduces_max_health() -> None:
    runtime, _rules, recorder, _ids = _runtime(
        {1: (), 2: ()},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(_accept_first)},
        triggers=_book(),
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, BENG_HUAI))
    runtime.set_phase_context(1, P1, "end")

    _dispatch_phase(runtime, P1, "end")

    assert state.players[P1].health == 3 and state.players[P1].max_health == 4
    invocations = [
        record.status
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == BENG_HUAI
    ]
    assert invocations == ["opportunity", "started", "committed", "completed"]
    decisions = [
        record
        for record in recorder.records
        if isinstance(record, DecisionRecord) and record.source_skill == BENG_HUAI
    ]
    assert len(decisions) == 1 and decisions[0].accepted

    second_runtime, _rules, _recorder, _ids = _runtime(
        {1: (), 2: ()},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(_choose_second)},
        triggers=_book(),
    )
    second_state = second_runtime.state
    second_state.players[P1].skills.append(SkillGrant(1, BENG_HUAI))
    second_runtime.set_phase_context(1, P1, "end")

    _dispatch_phase(second_runtime, P1, "end")

    assert second_state.players[P1].health == 4
    assert second_state.players[P1].max_health == 3
    assert second_state.invariant_violations() == []


def test_jian_ji_forbids_response_at_or_below_owner_max_health_only_for_owner_cards() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (SLASH,), 2: (EVADE,), 3: (EVADE,)},
        seats=(1, 2, 3),
        policies={P2: ScriptedPolicy(_accept_first), P3: ScriptedPolicy(_accept_first)},
        triggers=_book(),
    )
    state = runtime.state
    state.players[P1].max_health = 4
    state.players[P1].health = 4
    state.players[P2].max_health = 4
    state.players[P2].health = 4
    state.players[P3].max_health = 5
    state.players[P3].health = 5
    state.players[P1].skills.append(SkillGrant(1, JIAN_JI))
    enter_play(runtime, 1, 1)

    equal_target = drive(runtime, rules.use_slash(P1, ids[1][0], P2))

    assert equal_target.status is BasicUseStatus.DAMAGED
    assert state.players[P2].health == 3
    assert not [
        record
        for record in recorder.records
        if isinstance(record, DecisionRecord)
        and record.context == "standard_military.basic/evade"
        and record.player == P2
    ]

    higher_runtime, higher_rules, higher_recorder, higher_ids = _runtime(
        {1: (SLASH,), 2: (), 3: (EVADE,)},
        seats=(1, 2, 3),
        policies={P3: ScriptedPolicy(_accept_first)},
        triggers=_book(),
    )
    higher_state = higher_runtime.state
    higher_state.players[P1].max_health = 4
    higher_state.players[P1].health = 4
    higher_state.players[P2].max_health = 4
    higher_state.players[P3].max_health = 5
    higher_state.players[P3].health = 5
    higher_state.players[P1].skills.append(SkillGrant(1, JIAN_JI))
    enter_play(higher_runtime, 1, 1)

    higher_target = drive(higher_runtime, higher_rules.use_slash(P1, higher_ids[1][0], P3))

    assert higher_target.status is BasicUseStatus.EVADED
    assert higher_state.players[P3].health == 5
    assert [
        record.player
        for record in higher_recorder.records
        if isinstance(record, DecisionRecord) and record.context == "standard_military.basic/evade"
    ] == [P3]

    unrelated_runtime, unrelated_rules, unrelated_recorder, unrelated_ids = _runtime(
        {2: (SLASH,), 3: (EVADE,)},
        seats=(1, 2, 3),
        policies={P3: ScriptedPolicy(_accept_first)},
        triggers=_book(),
    )
    unrelated_state = unrelated_runtime.state
    unrelated_state.players[P1].max_health = 5
    unrelated_state.players[P2].max_health = 4
    unrelated_state.players[P3].max_health = 4
    unrelated_state.players[P3].health = 4
    unrelated_state.players[P1].skills.append(SkillGrant(1, JIAN_JI))
    enter_play(unrelated_runtime, 2, 1)

    unrelated = drive(
        unrelated_runtime,
        unrelated_rules.use_slash(P2, unrelated_ids[2][0], P3),
    )

    assert unrelated.status is BasicUseStatus.EVADED
    assert [
        record.player
        for record in unrelated_recorder.records
        if isinstance(record, DecisionRecord) and record.context == "standard_military.basic/evade"
    ] == [P3]
    assert unrelated_state.invariant_violations() == []


def test_change_max_health_action_revalidates_dead_target_and_floor() -> None:
    from sgs.rules.domain import ChangeMaxHealth

    runtime, rules, _recorder, _ids = _runtime({1: (), 2: ()}, seats=(1, 2))
    state = runtime.state
    action = ChangeMaxHealth(target=P1, delta=-3, reason="test: reduce max health").bind(
        rules.context
    )
    assert action.available()
    assert drive(runtime, action) == 1
    assert state.players[P1].max_health == 1

    too_low = ChangeMaxHealth(target=P1, delta=-1, reason="test: below floor").bind(rules.context)
    assert not too_low.available()
    with pytest.raises(RuleViolation, match="below 1"):
        drive(runtime, too_low)

    state.players[P1].alive = False
    with pytest.raises(RuleViolation, match="dead player"):
        drive(
            runtime,
            ChangeMaxHealth(
                target=P1,
                delta=1,
                reason="test: dead target",
            ).bind(rules.context),
        )


def test_bao_xi_is_registered_as_grantable_partial_identity() -> None:
    definition = _book().definition(BAO_XI)
    assert definition.display_name == "暴袭"
    assert definition.capabilities == ()
    assert definition.description.startswith("用户设计草案（未实现自身条款）")
