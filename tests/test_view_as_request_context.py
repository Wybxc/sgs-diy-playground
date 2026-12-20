"""Typed use/play context for production view-as conversions.

The historical baseline distinguishes ordinary proactive use from a card
requesting that a player use or play a logical card, and distinguishes
"your card" from "your hand card". These tests exercise those distinctions
through the production card-use, response and dying-rescue entries.
"""

from __future__ import annotations

from typing import Any

from generals.guan_yu import WUSHENG, GuanYu
from generals.hua_tuo import JIJIU, HuaTuo
from generals.zhen_ji import QINGGUO, ZhenJi
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.trace import EventRecord
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import CardOperation, CardRequest, RuleContext
from sgs.rules.domain.cardrequest import request_card
from sgs.rules.domain.responsequery import ResponsePurpose
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.actions import generate_play_actions
from sgs.rules.standard_military.basic import (
    PEACH,
    SLASH,
    BasicCardRules,
    BasicUseStatus,
)
from sgs.rules.standard_military.tricks import BORROW_SWORD, TrickCardRules
from sgs.rules.standard_military.usage import UseCardRequest, UsePermission, UseWaiver, use_card
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)


def _book(*generals: type[object]) -> RuleBook:
    registry = ContentRegistry()
    package = ExtensionPackage.from_generals(
        name="test.production-view-as-request-context",
        version="1",
        generals=generals,
    )
    registry.install(package, digest="c" * 64)
    return RuleBook(registry.resolve())


def _grant(state: Any, player: PlayerId, skill: Any) -> None:
    state.players[player].skills.append(SkillGrant(1, skill))


def _move_equipment(state: Any, owner: PlayerId, name: str) -> CardId:
    card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, owner))
    return card


def test_borrow_sword_accepts_off_turn_wusheng_converted_slash() -> None:
    runtime, _basic, recorder, ids = _runtime(
        {1: (BORROW_SWORD,), 2: (PEACH,), 3: ()},
        seats=(1, 2, 3),
        triggers=_book(GuanYu),
    )
    state = runtime.state
    borrow = ids[1][0]
    red_card = ids[2][0]
    _grant(state, P2, WUSHENG)
    weapon = _move_equipment(state, P2, "青釭剑")
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, TrickCardRules(runtime).use_borrow_sword(P1, borrow, P2, P3))

    assert outcome.slash is not None
    logical = outcome.slash.committed.logical
    assert (logical.name, logical.operation, logical.materials) == (
        SLASH,
        CardOperation.USE,
        (red_card,),
    )
    assert logical.source_skill == WUSHENG and logical.virtual
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == (weapon,)
    assert state.players[P3].health == 3
    assert state.hand(P2) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (red_card, borrow)
    assert state.invariant_violations() == []
    committed = [
        record
        for record in recorder.records
        if isinstance(record, EventRecord)
        and record.timing == "card_committed"
        and record.source_skill == WUSHENG
    ]
    assert len(committed) == 1
    assert committed[0].payload["operation"] == "use"


def test_wusheng_allows_a_red_equipment_card_as_conversion_material() -> None:
    runtime, _basic, _recorder, _ids = _runtime(
        {1: (), 2: ()},
        seats=(1, 2),
        triggers=_book(GuanYu),
    )
    state = runtime.state
    _grant(state, P1, WUSHENG)
    equipment = _move_equipment(state, P1, "赤兔")
    enter_play(runtime, 1, 1)
    rules = BasicCardRules(runtime)

    actions = tuple(generate_play_actions(rules, P1).iter_actions())
    converted = [
        action
        for action in actions
        if isinstance(action, UseCardRequest)
        and action.source_skill == WUSHENG
        and action.materials == (equipment,)
    ]
    assert len(converted) == 1
    assert converted[0].name == SLASH and converted[0].targets == (P2,)

    execution = drive(runtime, use_card(rules, converted[0]))

    assert execution.outcome.status is BasicUseStatus.DAMAGED
    assert execution.committed.logical.source_skill == WUSHENG
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (equipment,)
    assert state.players[P2].health == 3
    assert state.invariant_violations() == []


def test_fresh_forced_converted_slash_uses_explicit_play_phase_waiver() -> None:
    runtime, _basic, _recorder, ids = _runtime(
        {1: (PEACH,), 2: ()},
        seats=(1, 2),
        triggers=_book(GuanYu),
    )
    state = runtime.state
    _grant(state, P1, WUSHENG)
    red_card = ids[1][0]
    enter_play(runtime, 2, 1)
    rules = BasicCardRules(runtime)
    request = UseCardRequest(
        user=P1,
        name=SLASH,
        materials=(red_card,),
        targets=(P2,),
        source_skill=WUSHENG,
        source_instance=1,
        permission=UsePermission(frozenset({UseWaiver.PLAY_PHASE})),
        reason="test.forced-converted-slash",
    )

    execution = drive(runtime, use_card(rules, request))

    assert execution.outcome.status is BasicUseStatus.DAMAGED
    assert execution.committed.logical.source_skill == WUSHENG
    assert execution.committed.logical.operation is CardOperation.USE
    assert state.players[P2].health == 3
    assert state.hand(P1) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (red_card,)
    assert state.invariant_violations() == []


def test_jijiu_rescues_with_a_red_equipped_card_outside_owner_turn() -> None:
    runtime, _basic, _recorder, ids = _runtime(
        {1: (), 2: (SLASH,)},
        seats=(1, 2),
        triggers=_book(HuaTuo),
    )
    state = runtime.state
    _grant(state, P1, JIJIU)
    equipment = _move_equipment(state, P1, "赤兔")
    slash = ids[2][0]
    state.players[P1].health = 1
    enter_play(runtime, 2, 1)

    outcome = drive(runtime, BasicCardRules(runtime).use_slash(P2, slash, P1))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.damage is not None and outcome.damage.dying is not None
    dying = outcome.damage.dying
    assert dying.rescued and not dying.died
    assert len(dying.rescues) == 1
    rescue = dying.rescues[0]
    assert rescue.rescuer == P1 and rescue.materials == (equipment,)
    assert rescue.use is not None
    assert rescue.use.logical.name == PEACH
    assert rescue.use.logical.operation is CardOperation.USE
    assert rescue.use.logical.source_skill == JIJIU
    assert state.players[P1].alive and state.players[P1].health == 1
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (equipment, slash)
    assert state.invariant_violations() == []


def test_qingguo_does_not_extend_black_hand_requirement_to_equipment() -> None:
    runtime, _basic, _recorder, ids = _runtime(
        {1: (SLASH,), 2: ()},
        seats=(1, 2),
        triggers=_book(ZhenJi),
    )
    state = runtime.state
    _grant(state, P2, QINGGUO)
    _move_equipment(state, P2, "青釭剑")
    slash = ids[1][0]
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, BasicCardRules(runtime).use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.response is None
    assert state.players[P2].health == 3
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2))[0] == next(
        item for item in state.cards if state.cards[item].name == "青釭剑"
    )


def test_qingguo_supports_formal_use_of_evade_from_black_hand_card() -> None:
    runtime, _basic, _recorder, ids = _runtime(
        {1: (), 2: ("铁索连环",)},
        seats=(1, 2),
        triggers=_book(ZhenJi),
    )
    state = runtime.state
    _grant(state, P2, QINGGUO)
    black_card = ids[2][0]

    request = CardRequest(
        player=P2,
        names=frozenset({"闪"}),
        operation=CardOperation.USE,
        prompt="是否使用一张【闪】？",
        options_prompt="请选择要使用的【闪】",
        label_prefix="使用",
        reason="test.qingguo-formal-use",
        purpose=ResponsePurpose.OTHER,
    )
    committed = drive(runtime, request_card(RuleContext.wrap(runtime), request))

    assert committed is not None
    assert committed.logical.name == "闪"
    assert committed.logical.operation is CardOperation.USE
    assert committed.logical.materials == (black_card,)
    assert committed.logical.source_skill == QINGGUO
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (black_card,)
