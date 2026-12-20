"""Production checks for Dong Zhuo's 僭极 draw clause on real health changes."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from experiments.original_designs.dong_zhuo import JIAN_JI
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord
from sgs.engine.state import SkillGrant
from sgs.rules.authoring import TriggerActivation
from sgs.rules.domain import ChangeMaxHealth, LoseHealth, RecoverHealth
from sgs.rules.sdk import RuleBook
from sgs.rules.sdk.loader import ExtensionLoader
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _accept_first, _runtime

P1, P2 = PlayerId(1), PlayerId(2)
ROOT = Path(__file__).resolve().parents[1]
DONG_ZHUO_SOURCE = ROOT / "experiments" / "original_designs" / "dong_zhuo.py"


def _book() -> RuleBook:
    return RuleBook(ExtensionLoader().load_paths([DONG_ZHUO_SOURCE]))


def _decline_optional(*_args: Any) -> Selection:
    choice = _args[2]
    assert isinstance(choice, ChoiceView)
    if choice.kind == "optional":
        return Selection("none")
    if choice.kind == "options":
        return pick(choice.options[-1].handle)
    return _accept_first(*_args)


def _accept_optional_first(*_args: Any) -> Selection:
    choice = _args[2]
    assert isinstance(choice, ChoiceView)
    if choice.kind == "optional":
        return Selection(
            "some",
            items=(pick(choice.children[0].options[0].handle),),
        )
    return _accept_first(*_args)


def _runtime_with_jian_ji(
    *,
    hand: tuple[str, ...] = (),
    policy: Any = None,
) -> tuple[Any, Any, Any]:
    policies = {P1: ScriptedPolicy(policy)} if policy is not None else None
    runtime, rules, recorder, _ids = _runtime(
        {1: hand, 2: ()},
        seats=(1, 2),
        policies=policies,
        triggers=_book(),
    )
    runtime.state.players[P1].skills.append(SkillGrant(1, JIAN_JI))
    return runtime, rules, recorder


def _events(recorder: Any, timing: str) -> list[EventRecord]:
    return [
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == timing
    ]


def test_jian_ji_draw_clause_is_mandatory_shared_health_trigger() -> None:
    definition = _book().definition(JIAN_JI)
    triggers = [trigger for trigger in definition.triggers if trigger.timing == "health.changed"]
    assert len(triggers) == 1
    assert triggers[0].activation is TriggerActivation.MANDATORY
    assert triggers[0].counter is None


def test_jian_ji_draws_once_when_max_reduction_clamps_both_values() -> None:
    runtime, rules, recorder = _runtime_with_jian_ji()
    state = runtime.state

    drive(
        runtime,
        ChangeMaxHealth(target=P1, delta=-1, reason="probe max reduction").bind(rules.context),
    )

    assert (state.players[P1].health, state.players[P1].max_health) == (3, 3)
    assert len(state.hand(P1)) == 1
    [event] = _events(recorder, "health.changed")
    assert event.payload["health_delta"] == -1
    assert event.payload["max_health_delta"] == -1
    assert event.payload["cause"] == "max_health_change"
    assert len(_events(recorder, "cards_drawn")) == 1
    invocations = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == JIAN_JI
    ]
    assert [record.status for record in invocations] == [
        "opportunity",
        "started",
        "committed",
        "completed",
    ]
    assert not [
        record
        for record in recorder.records
        if isinstance(record, DecisionRecord) and record.source_skill == JIAN_JI
    ]


def test_jian_ji_draws_for_max_increase_health_loss_and_recovery_separately() -> None:
    runtime, rules, recorder = _runtime_with_jian_ji()
    state = runtime.state
    drive(
        runtime,
        ChangeMaxHealth(target=P1, delta=1, reason="probe max increase").bind(rules.context),
    )
    assert (state.players[P1].health, state.players[P1].max_health) == (4, 5)
    assert len(state.hand(P1)) == 1

    state.players[P1].health = 2
    drive(runtime, RecoverHealth(target=P1, amount=2, reason="probe recovery").bind(rules.context))
    assert state.players[P1].health == 4
    assert len(state.hand(P1)) == 2

    drive(
        runtime,
        LoseHealth(target=P1, amount=1, reason="probe health loss").bind(rules.context),
    )
    assert state.players[P1].health == 3
    assert len(state.hand(P1)) == 3
    facts = _events(recorder, "health.changed")
    actual_deltas = [
        (event.payload["health_delta"], event.payload["max_health_delta"]) for event in facts
    ]
    assert actual_deltas == [(0, 1), (2, 0), (-1, 0)]
    assert len(_events(recorder, "cards_drawn")) == 3


def test_jian_ji_no_draw_after_grant_removed() -> None:
    runtime, rules, recorder = _runtime_with_jian_ji()
    state = runtime.state
    state.players[P1].skills.clear()

    drive(
        runtime,
        ChangeMaxHealth(target=P1, delta=1, reason="probe without 僭极").bind(rules.context),
    )

    assert state.players[P1].max_health == 5
    assert state.hand(P1) == ()
    assert not [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == JIAN_JI
    ]
    assert len(_events(recorder, "health.changed")) == 1


def test_jian_ji_lethal_damage_draws_before_dying_and_death() -> None:
    runtime, rules, recorder = _runtime_with_jian_ji(policy=_decline_optional)
    state = runtime.state
    state.players[P1].health = 1
    enter_play(runtime, P1, 1)

    drive(
        runtime,
        LoseHealth(target=P1, amount=1, reason="probe lethal loss").bind(rules.context),
    )

    assert not state.players[P1].alive and state.players[P1].health == 0
    assert state.hand(P1) == ()
    assert len(_events(recorder, "cards_drawn")) == 1
    health = next(event for event in _events(recorder, "health.changed"))
    drawn = next(event for event in _events(recorder, "cards_drawn"))
    dying = next(event for event in _events(recorder, "dying.enter"))
    assert health.seq < drawn.seq < dying.seq
    assert health.payload["alive"] is True
    invocations = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == JIAN_JI
    ]
    assert [record.status for record in invocations] == [
        "opportunity",
        "started",
        "committed",
        "completed",
    ]


def test_jian_ji_draws_again_after_actual_rescue_recovery() -> None:
    runtime, rules, recorder = _runtime_with_jian_ji(hand=("桃",), policy=_accept_optional_first)
    state = runtime.state
    state.players[P1].health = 1
    peach = state.hand(P1)[0]
    enter_play(runtime, P1, 1)

    drive(
        runtime,
        LoseHealth(target=P1, amount=1, reason="probe rescued loss").bind(rules.context),
    )

    assert state.players[P1].alive and state.players[P1].health == 1
    assert peach not in state.hand(P1)
    assert len(state.hand(P1)) == 2
    assert len(_events(recorder, "health.changed")) == 2
    assert len(_events(recorder, "cards_drawn")) == 2
    assert len(_events(recorder, "healed")) == 1
    facts = _events(recorder, "health.changed")
    assert [event.payload["health_delta"] for event in facts] == [-1, 1]


def test_jian_ji_survives_nested_damage_with_one_draw_before_damage_after() -> None:
    from sgs.rules.standard_military.basic import SLASH, BasicCardRules

    runtime, _rules, recorder, _ids = _runtime(
        {1: (), 2: (SLASH,)},
        seats=(1, 2),
        triggers=_book(),
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, JIAN_JI))
    slash = state.hand(P2)[0]
    enter_play(runtime, P2, 1)

    outcome = drive(runtime, BasicCardRules(runtime).use_slash(P2, slash, P1))

    assert outcome.damage is not None and outcome.damage.dealt == 1
    assert len(state.hand(P1)) == 1
    health = next(event for event in _events(recorder, "health.changed"))
    drawn = next(event for event in _events(recorder, "cards_drawn"))
    after = next(event for event in _events(recorder, "damage.after"))
    assert health.seq < drawn.seq < after.seq
