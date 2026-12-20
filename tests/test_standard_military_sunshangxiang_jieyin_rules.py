"""Production 孙尚香·结姻 active skill: gender filter, discard cost, dual recovery."""

from __future__ import annotations

from typing import Any

from generals.sun_shang_xiang import JIEYIN, SunShangXiang
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord, StateRecord
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import describe
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.actions import (
    UseActive,
    execute_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.basic import PEACH, SLASH
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime

P1, P2, P3, P4 = PlayerId(1), PlayerId(2), PlayerId(3), PlayerId(4)


def _book(*generals: type[object]) -> RuleBook:
    registry = ContentRegistry()
    package = ExtensionPackage.from_generals(
        name="test.production-jieyin",
        version="1",
        generals=generals,
    )
    registry.install(package, digest="c" * 64)
    return RuleBook(registry.resolve())


def _grant(state: Any, player: PlayerId, skill: Any, instance: int = 1) -> None:
    state.players[player].skills.append(SkillGrant(instance, skill))


def _jieyin_offers(rules: Any, player: PlayerId) -> list[UseActive]:
    return [
        action
        for action in generate_play_actions(rules, player)
        if isinstance(action, UseActive) and action.skill == JIEYIN
    ]


def test_jieyin_offer_requires_play_phase_two_cards_and_wounded_male_target() -> None:
    book = _book(SunShangXiang)
    runtime, rules, _recorder, _ids = _runtime(
        {1: (SLASH, PEACH), 2: ()},
        seats=(1, 2),
        triggers=book,
    )
    state = runtime.state
    _grant(state, P1, JIEYIN)
    state.players[P1].gender = "female"
    state.players[P2].gender = "male"

    assert book.active_requests(runtime, state, P1) == ()
    enter_play(runtime, P1, 1)
    assert _jieyin_offers(rules, P1) == []

    state.players[P2].health = 3
    offers = _jieyin_offers(rules, P1)
    assert len(offers) == 1
    assert offers[0].offer.label == "结姻：弃置两张手牌，令一名已受伤男性角色与你各回复1点体力"

    state.players[P2].gender = "female"
    assert _jieyin_offers(rules, P1) == []
    state.players[P2].gender = "male"

    state.players[P2].alive = False
    assert _jieyin_offers(rules, P1) == []
    state.players[P2].alive = True

    state.move_cards((state.hand(P1)[0],), ZoneRef(ZoneKind.DISCARD))
    assert _jieyin_offers(rules, P1) == []


def test_jieyin_discards_two_cards_and_heals_chosen_male_and_self() -> None:
    def chooser(_observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        if request.context.reason == "standard.jieyin/discard":
            assert request.context.invocation_id is None
            assert view.kind == "subset" and (view.minimum, view.maximum) == (2, 2)
            assert [option.label for option in view.options] == [
                describe(state.cards[slash]),
                describe(state.cards[peach]),
            ]
            return Selection(
                "list", items=(pick(view.options[0].handle), pick(view.options[1].handle))
            )
        if request.context.reason == "standard.jieyin/choose_one":
            assert request.context.invocation_id is not None
            labels = [option.label for option in view.options]
            assert labels == [
                "令seat-2与你各回复1点体力",
                "令seat-3与你各回复1点体力",
            ]
            selected = next(option for option in view.options if option.label == labels[1])
            return pick(selected.handle)
        raise AssertionError(f"unexpected decision {request.context.reason}")

    runtime, rules, recorder, ids = _runtime(
        {1: (SLASH, PEACH), 2: (), 3: ()},
        seats=(1, 2, 3),
        policies={P1: ScriptedPolicy(chooser)},
        triggers=_book(SunShangXiang),
    )
    state = runtime.state
    _grant(state, P1, JIEYIN)
    state.players[P1].gender = "female"
    state.players[P2].gender = "male"
    state.players[P3].gender = "male"
    state.players[P1].health = 2
    state.players[P2].health = 2
    state.players[P3].health = 2
    slash, peach = ids[1]
    enter_play(runtime, P1, 1)
    [offer] = _jieyin_offers(rules, P1)

    drive(runtime, execute_play_action(rules, P1, offer))

    assert state.hand(P1) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (slash, peach)
    assert (state.players[P1].health, state.players[P2].health, state.players[P3].health) == (
        3,
        2,
        3,
    )
    assert runtime.counter(P1, offer.instance, "used_this_phase") == 1
    assert _jieyin_offers(rules, P1) == []

    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert [(record.player, record.context) for record in decisions] == [
        (P1, "standard.jieyin/discard"),
        (P1, "standard.jieyin/choose_one"),
    ]
    assert decisions[0].source_skill == JIEYIN and decisions[0].invocation_id is None
    assert decisions[1].source_skill == JIEYIN and decisions[1].invocation_id is not None
    invocations = [record for record in recorder.records if isinstance(record, InvocationRecord)]
    assert [(record.skill, record.status) for record in invocations] == [
        (JIEYIN, "committed"),
        (JIEYIN, "started"),
        (JIEYIN, "completed"),
    ]
    assert decisions[1].invocation_id == invocations[0].invocation_id
    states = [record for record in recorder.records if isinstance(record, StateRecord)]
    discarded = next(record for record in states if record.reason == "结姻：弃置两张手牌")
    healed_states = [record for record in states if record.reason == "结姻：回复1点体力"]
    assert discarded.invocation_id == invocations[0].invocation_id
    assert all(record.invocation_id == invocations[0].invocation_id for record in healed_states)
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    healed = [event for event in events if event.timing == "healed"]
    assert [(event.actor, event.targets) for event in healed] == [
        (P1, (P3,)),
        (P1, (P1,)),
    ]
    assert all(event.source_skill == JIEYIN for event in healed)
    assert state.invariant_violations() == []

    state.move_cards(state.cards_in(ZoneRef(ZoneKind.DECK))[:2], ZoneRef(ZoneKind.HAND, P1))
    enter_play(runtime, P1, 2)
    assert len(_jieyin_offers(rules, P1)) == 1


def test_jieyin_skips_self_recovery_when_activator_is_full_health() -> None:
    def chooser(_observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        assert request.context.reason == "standard.jieyin/discard"
        return Selection("list", items=tuple(pick(option.handle) for option in view.options))

    runtime, rules, recorder, ids = _runtime(
        {1: (SLASH, PEACH), 2: ()},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(chooser)},
        triggers=_book(SunShangXiang),
    )
    state = runtime.state
    _grant(state, P1, JIEYIN)
    state.players[P1].gender = "female"
    state.players[P2].gender = "male"
    state.players[P1].max_health = 3
    state.players[P1].health = 3
    state.players[P2].health = 2
    slash, peach = ids[1]
    enter_play(runtime, P1, 1)
    [offer] = _jieyin_offers(rules, P1)

    drive(runtime, execute_play_action(rules, P1, offer))

    assert state.players[P1].health == 3 and state.players[P2].health == 3
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (slash, peach)
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    healed = [event for event in events if event.timing == "healed"]
    assert [(event.actor, event.targets) for event in healed] == [(P1, (P2,))]
    assert len(state.hand(P1)) == 0
    assert state.invariant_violations() == []


def test_jieyin_single_wounded_male_target_auto_executes_without_target_decision() -> None:
    def chooser(_observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        assert request.context.reason == "standard.jieyin/discard"
        return Selection("list", items=tuple(pick(option.handle) for option in view.options))

    runtime, rules, recorder, ids = _runtime(
        {1: (SLASH, PEACH), 2: ()},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(chooser)},
        triggers=_book(SunShangXiang),
    )
    state = runtime.state
    _grant(state, P1, JIEYIN)
    state.players[P1].gender = "female"
    state.players[P2].gender = "male"
    state.players[P1].health = 2
    state.players[P2].health = 2
    slash, peach = ids[1]
    enter_play(runtime, P1, 1)
    [offer] = _jieyin_offers(rules, P1)

    drive(runtime, execute_play_action(rules, P1, offer))

    assert (state.players[P1].health, state.players[P2].health) == (3, 3)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (slash, peach)
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert [record.context for record in decisions] == ["standard.jieyin/discard"]
    assert state.invariant_violations() == []
