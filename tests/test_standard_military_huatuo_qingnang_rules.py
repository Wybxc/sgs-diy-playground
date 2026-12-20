"""Production 华佗·青囊 active skill: wounded targeting, cost, recovery and limit."""

from __future__ import annotations

from typing import Any

import pytest

from generals.hua_tuo import QINGNANG, HuaTuo
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord, StateRecord
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import RuleViolation, describe
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.actions import (
    UseActive,
    execute_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.basic import PEACH, SLASH
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime

P1, P2 = PlayerId(1), PlayerId(2)


def _book(*generals: type[object]) -> RuleBook:
    registry = ContentRegistry()
    package = ExtensionPackage.from_generals(
        name="test.production-qingnang",
        version="1",
        generals=generals,
    )
    registry.install(package, digest="e" * 64)
    return RuleBook(registry.resolve())


def _grant(state: Any, player: PlayerId, skill: Any, instance: int = 1) -> None:
    state.players[player].skills.append(SkillGrant(instance, skill))


def _qingnang_offers(rules: Any, player: PlayerId) -> list[UseActive]:
    return [
        action
        for action in generate_play_actions(rules, player)
        if isinstance(action, UseActive) and action.skill == QINGNANG
    ]


def test_qingnang_offer_requires_play_phase_wounded_target_and_hand_card() -> None:
    runtime, rules, _recorder, _ids = _runtime(
        {1: (SLASH, PEACH), 2: ()},
        seats=(1, 2),
        triggers=_book(HuaTuo),
    )
    state = runtime.state
    _grant(state, P1, QINGNANG)

    enter_play(runtime, P1, 1)
    assert _qingnang_offers(rules, P1) == []

    state.players[P2].health = 3
    offers = _qingnang_offers(rules, P1)
    assert len(offers) == 1
    assert offers[0].offer.label == "青囊：弃置一张手牌，令一名已受伤角色回复1点体力"

    empty_runtime, empty_rules, _empty_recorder, _empty_ids = _runtime(
        {1: (), 2: ()},
        seats=(1, 2),
        triggers=_book(HuaTuo),
    )
    empty_state = empty_runtime.state
    _grant(empty_state, P1, QINGNANG)
    empty_state.players[P2].health = 3
    enter_play(empty_runtime, P1, 1)
    assert _qingnang_offers(empty_rules, P1) == []

    dead_runtime, dead_rules, _dead_recorder, _dead_ids = _runtime(
        {1: (SLASH,), 2: ()},
        seats=(1, 2),
        triggers=_book(HuaTuo),
    )
    dead_state = dead_runtime.state
    _grant(dead_state, P1, QINGNANG)
    dead_state.players[P2].health = 3
    dead_state.players[P2].alive = False
    enter_play(dead_runtime, P1, 1)
    assert _qingnang_offers(dead_rules, P1) == []


def test_qingnang_discards_selected_card_and_recovers_chosen_wounded_player() -> None:
    def chooser(_observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        if request.context.reason == "standard.qingnang/discard":
            assert request.context.invocation_id is None
            assert view.kind == "subset" and (view.minimum, view.maximum) == (1, 1)
            assert [option.label for option in view.options] == [
                describe(state.cards[slash]),
                describe(state.cards[peach]),
            ]
            return Selection("list", items=(pick(view.options[1].handle),))
        if request.context.reason == "standard.qingnang/choose_one":
            assert request.context.invocation_id is not None
            labels = [option.label for option in view.options]
            assert labels == ["令seat-1回复1点体力", "令seat-2回复1点体力"]
            selected = next(
                option for option in view.options if option.label == "令seat-2回复1点体力"
            )
            return pick(selected.handle)
        raise AssertionError(f"unexpected decision {request.context.reason}")

    runtime, rules, recorder, ids = _runtime(
        {1: (SLASH, PEACH), 2: ()},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(chooser)},
        triggers=_book(HuaTuo),
    )
    state = runtime.state
    _grant(state, P1, QINGNANG)
    slash, peach = ids[1]
    state.players[P1].health = 3
    state.players[P2].health = 2
    enter_play(runtime, P1, 1)
    [offer] = _qingnang_offers(rules, P1)

    drive(runtime, execute_play_action(rules, P1, offer))

    assert state.hand(P1) == (slash,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (peach,)
    assert (state.players[P1].health, state.players[P2].health) == (3, 3)
    assert runtime.counter(P1, offer.instance, "used_this_phase") == 1
    assert _qingnang_offers(rules, P1) == []

    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert [(record.player, record.context) for record in decisions] == [
        (P1, "standard.qingnang/discard"),
        (P1, "standard.qingnang/choose_one"),
    ]
    assert decisions[0].source_skill == QINGNANG and decisions[0].invocation_id is None
    assert decisions[1].source_skill == QINGNANG and decisions[1].invocation_id is not None
    invocations = [record for record in recorder.records if isinstance(record, InvocationRecord)]
    assert [(record.skill, record.status) for record in invocations] == [
        (QINGNANG, "committed"),
        (QINGNANG, "started"),
        (QINGNANG, "completed"),
    ]
    assert decisions[1].invocation_id == invocations[0].invocation_id
    states = [record for record in recorder.records if isinstance(record, StateRecord)]
    discarded = next(record for record in states if record.reason == "青囊：弃置一张手牌")
    healed_state = next(record for record in states if record.reason == "青囊：回复1点体力")
    assert discarded.invocation_id == healed_state.invocation_id == invocations[0].invocation_id
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    healed = [event for event in events if event.timing == "healed"]
    assert len(healed) == 1
    assert healed[0].actor == P1 and healed[0].targets == (P2,)
    assert healed[0].source_skill == QINGNANG
    assert healed[0].invocation_id == invocations[0].invocation_id
    assert healed[0].payload == {
        "target": int(P2),
        "before": 2,
        "after": 3,
        "requested": 1,
        "recovered": 1,
    }
    assert state.invariant_violations() == []

    enter_play(runtime, P1, 2)
    assert len(_qingnang_offers(rules, P1)) == 1


def test_qingnang_resets_in_a_new_same_turn_play_phase_but_not_while_dying() -> None:
    def chooser(_observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        if view.kind == "subset":
            return Selection("list", items=(pick(view.options[0].handle),))
        return pick(view.options[0].handle)

    book = _book(HuaTuo)
    runtime, rules, _recorder, _ids = _runtime(
        {1: (SLASH, PEACH), 2: ()},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(chooser)},
        triggers=book,
    )
    state = runtime.state
    _grant(state, P1, QINGNANG)
    state.players[P2].health = 3
    enter_play(runtime, P1, 1)
    [offer] = _qingnang_offers(rules, P1)
    drive(runtime, execute_play_action(rules, P1, offer))
    assert runtime.counter(P1, offer.instance, "used_this_phase") == 1
    assert _qingnang_offers(rules, P1) == []

    runtime.set_phase_context(1, P1, "end")
    runtime.set_phase_context(1, P1, "play")
    assert runtime.counter(P1, offer.instance, "used_this_phase") == 0
    state.players[P2].health = 3
    [again] = _qingnang_offers(rules, P1)
    assert again.instance == offer.instance

    state.players[P1].health = 0
    assert book.active_requests(runtime, state, P1) == ()


def test_qingnang_single_wounded_target_executes_without_a_target_decision() -> None:
    def chooser(_observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        assert request.context.reason == "standard.qingnang/discard"
        peach_option = next(
            option for option in view.options if option.label == describe(state.cards[peach])
        )
        return Selection("list", items=(pick(peach_option.handle),))

    runtime, rules, recorder, ids = _runtime(
        {1: (SLASH, PEACH), 2: ()},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(chooser)},
        triggers=_book(HuaTuo),
    )
    state = runtime.state
    _grant(state, P1, QINGNANG)
    slash, peach = ids[1]
    state.players[P1].health = 2
    enter_play(runtime, P1, 1)
    [offer] = _qingnang_offers(rules, P1)

    drive(runtime, execute_play_action(rules, P1, offer))

    assert state.hand(P1) == (slash,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (peach,)
    assert state.players[P1].health == 3 and state.players[P2].health == 4
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert [record.context for record in decisions] == ["standard.qingnang/discard"]
    healed = [
        event
        for event in recorder.records
        if isinstance(event, EventRecord) and event.timing == "healed"
    ]
    assert len(healed) == 1 and healed[0].source_skill == QINGNANG
    assert healed[0].targets == (P1,) and healed[0].payload["recovered"] == 1


def test_qingnang_targets_are_revalidated_when_no_wounded_player_remains() -> None:
    runtime, rules, _recorder, ids = _runtime(
        {1: (SLASH,), 2: ()},
        seats=(1, 2),
        triggers=_book(HuaTuo),
    )
    state = runtime.state
    _grant(state, P1, QINGNANG)
    state.players[P2].health = 3
    enter_play(runtime, P1, 1)
    [offer] = _qingnang_offers(rules, P1)

    state.players[P2].health = 4
    before = state.snapshot()
    with pytest.raises(RuleViolation, match="no longer legal"):
        drive(runtime, execute_play_action(rules, P1, offer))
    assert state.snapshot() == before
    assert state.hand(P1) == (ids[1][0],)
