"""Production response-window view-as conversions for 甄姬·倾国 and 华佗·急救."""

from __future__ import annotations

from typing import Any

from generals.hua_tuo import JIJIU, HuaTuo
from generals.zhen_ji import QINGGUO, ZhenJi
from sgs.contracts.ids import PlayerId
from sgs.contracts.trace import EventRecord
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import CardOperation
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.actions import generate_play_actions
from sgs.rules.standard_military.basic import (
    EVADE,
    PEACH,
    SLASH,
    BasicUseStatus,
)
from sgs.rules.standard_military.tricks import ARCHERY, TrickCardRules
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime

P1, P2 = PlayerId(1), PlayerId(2)
BLACK_CARD = "铁索连环"
RED_CARD = "无中生有"


def _book(*generals: type[object]) -> RuleBook:
    registry = ContentRegistry()
    package = ExtensionPackage.from_generals(
        name="test.production-response-conversion",
        version="1",
        generals=generals,
    )
    registry.install(package, digest="e" * 64)
    return RuleBook(registry.resolve())


def _grant(state: Any, player: PlayerId, skill: Any) -> None:
    state.players[player].skills.append(SkillGrant(1, skill))


def _converted_card_event(recorder: Any, source_skill: Any) -> EventRecord:
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    matching = [
        event
        for event in events
        if event.timing == "card_committed" and event.source_skill == source_skill
    ]
    assert len(matching) == 1
    return matching[0]


def test_qingguo_converts_black_hand_card_to_an_evade_response() -> None:
    book = _book(ZhenJi)
    runtime, rules, recorder, ids = _runtime(
        {1: (SLASH,), 2: (BLACK_CARD, RED_CARD)},
        seats=(1, 2),
        triggers=book,
    )
    state = runtime.state
    _grant(state, P2, QINGGUO)
    slash = ids[1][0]
    black_card, red_card = ids[2]
    enter_play(runtime, 1, 1)

    proposed = book.virtual_cards(state, P2, "respond")
    assert [
        (card.name, card.materials, card.use, card.source_skill, card.source_instance)
        for card in proposed
    ] == [("闪", (black_card,), "respond", QINGGUO, 1)]
    assert book.virtual_cards(state, P2, "play") == ()

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.EVADED
    assert outcome.response is not None
    logical = outcome.response.logical
    assert (
        logical.name,
        logical.operation,
        logical.materials,
        logical.source_skill,
        logical.source_instance,
    ) == (EVADE, CardOperation.PLAY, (black_card,), QINGGUO, 1)
    assert logical.virtual
    assert outcome.response_use is not None
    assert outcome.response_use.logical == logical
    assert state.hand(P2) == (red_card,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (black_card, slash)
    assert (state.players[P1].health, state.players[P2].health) == (4, 4)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []
    committed = _converted_card_event(recorder, QINGGUO)
    assert committed.source_card is None
    assert committed.payload == {
        "player": int(P2),
        "name": EVADE,
        "operation": "play",
        "materials": [int(black_card)],
        "virtual": True,
        "source_instance": 1,
    }


def test_qingguo_leaves_red_cards_and_physical_evades_unchanged() -> None:
    book = _book(ZhenJi)
    runtime, rules, recorder, ids = _runtime(
        {1: (SLASH,), 2: (RED_CARD, EVADE)},
        seats=(1, 2),
        triggers=book,
    )
    state = runtime.state
    _grant(state, P2, QINGGUO)
    slash = ids[1][0]
    red_card, evade = ids[2]
    enter_play(runtime, 1, 1)
    assert book.virtual_cards(state, P2, "respond") == ()

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.EVADED
    assert outcome.response is not None
    assert outcome.response.logical.source_skill is None
    assert outcome.response.logical.materials == (evade,)
    assert state.hand(P2) == (red_card,)
    assert not any(
        isinstance(record, EventRecord) and record.source_skill == QINGGUO
        for record in recorder.records
    )

    red_runtime, red_rules, _red_recorder, red_ids = _runtime(
        {1: (SLASH,), 2: (RED_CARD,)},
        seats=(1, 2),
        triggers=_book(ZhenJi),
    )
    red_state = red_runtime.state
    _grant(red_state, P2, QINGGUO)
    enter_play(red_runtime, 1, 1)

    hurt = drive(red_runtime, red_rules.use_slash(P1, red_ids[1][0], P2))

    assert hurt.status is BasicUseStatus.DAMAGED
    assert hurt.damage is not None and hurt.damage.dealt == 1
    assert red_state.players[P2].health == 3
    assert red_state.hand(P2) == (red_card,)


def test_qingguo_converted_evade_answers_archery_area_response() -> None:
    runtime, basic, _recorder, ids = _runtime(
        {1: (ARCHERY,), 2: (BLACK_CARD,)},
        seats=(1, 2),
        triggers=_book(ZhenJi),
    )
    state = runtime.state
    _grant(state, P2, QINGGUO)
    archery = ids[1][0]
    black_card = ids[2][0]
    enter_play(runtime, 1, 1)
    rules = TrickCardRules(runtime)
    request = next(
        action
        for action in generate_play_actions(basic, P1)
        if isinstance(action, UseCardRequest) and action.name == ARCHERY
    )

    execution = drive(runtime, use_card(rules, request))
    outcome = execution.outcome

    assert outcome.results[0].target == P2
    assert outcome.results[0].evade == black_card
    assert outcome.results[0].damage is None
    assert state.players[P2].health == 4
    assert state.hand(P2) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (black_card, archery)


def test_jijiu_converts_red_hand_card_to_peach_during_outside_turn_dying() -> None:
    book = _book(HuaTuo)
    runtime, rules, recorder, ids = _runtime(
        {1: (RED_CARD,), 2: (SLASH,)},
        seats=(1, 2),
        triggers=book,
    )
    state = runtime.state
    _grant(state, P1, JIJIU)
    red_card = ids[1][0]
    slash = ids[2][0]
    state.players[P1].health = 1
    enter_play(runtime, 2, 1)

    proposed = book.virtual_cards(state, P1, "play")
    assert [
        (card.name, card.materials, card.use, card.source_skill, card.source_instance)
        for card in proposed
    ] == [("桃", (red_card,), "play", JIJIU, 1)]
    assert book.virtual_cards(state, P1, "respond") == ()

    outcome = drive(runtime, rules.use_slash(P2, slash, P1))

    assert outcome.status is BasicUseStatus.DAMAGED
    damage = outcome.damage
    assert damage is not None
    dying = damage.dying
    assert dying is not None and dying.rescued and not dying.died
    assert (dying.target, dying.source, dying.health_after) == (P1, P2, 1)
    assert [(rescue.rescuer, rescue.card) for rescue in dying.rescues] == [(P1, red_card)]
    rescue = dying.rescues[0]
    assert rescue.recovery.recovered == 1
    assert rescue.use is not None
    logical = rescue.use.logical
    assert (
        logical.name,
        logical.operation,
        logical.materials,
        logical.source_skill,
        logical.source_instance,
    ) == (PEACH, CardOperation.USE, (red_card,), JIJIU, 1)
    assert logical.virtual
    assert state.hand(P1) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (red_card, slash)
    assert state.players[P1].alive and state.players[P1].health == 1
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []
    committed = _converted_card_event(recorder, JIJIU)
    assert committed.source_card is None
    assert committed.payload == {
        "player": int(P1),
        "name": PEACH,
        "operation": "use",
        "materials": [int(red_card)],
        "virtual": True,
        "source_instance": 1,
    }


def test_jijiu_is_unavailable_during_owner_turn_and_ignores_black_or_peach() -> None:
    book = _book(HuaTuo)
    runtime, _rules, _recorder, ids = _runtime(
        {1: (RED_CARD, BLACK_CARD, PEACH), 2: ()},
        seats=(1, 2),
        triggers=book,
    )
    state = runtime.state
    _grant(state, P1, JIJIU)
    red_card = ids[1][0]

    enter_play(runtime, P1, 1)
    assert book.virtual_cards(state, P1, "play") == ()
    assert book.virtual_cards(state, P1, "respond") == ()

    enter_play(runtime, P2, 1)
    offered = book.virtual_cards(state, P1, "play")
    assert [card.materials for card in offered] == [(red_card,)]
    assert offered[0].name == PEACH
