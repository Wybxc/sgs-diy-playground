"""Production card use and action space for converted view-as Slashes."""

from __future__ import annotations

import pytest

from generals.guan_yu import WUSHENG, GuanYu
from sgs.contracts.ids import PlayerId
from sgs.contracts.trace import EventRecord, InvocationRecord
from sgs.engine.state import GameState, SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import CardOperation
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.actions import (
    EndPlay,
    describe_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.basic import (
    PEACH,
    SLASH,
    WINE,
    BasicRuleViolation,
    BasicUseOutcome,
    BasicUseStatus,
)
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _mark_value, _runtime

P1, P2 = PlayerId(1), PlayerId(2)
VINE_ARMOR = "藤甲"


def _book(*generals: type[object]) -> RuleBook:
    registry = ContentRegistry()
    package = ExtensionPackage.from_generals(
        name="test.production-view-as",
        version="1",
        generals=generals,
    )
    registry.install(package, digest="e" * 64)
    return RuleBook(registry.resolve())


def _equip(state: GameState, player: PlayerId, name: str) -> int:
    card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return card


def test_wusheng_converted_slash_is_an_action_space_request_and_uses_unified_settlement() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (PEACH,), 2: ()}, seats=(1, 2), triggers=_book(GuanYu)
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, WUSHENG))
    red_card = ids[1][0]
    enter_play(runtime, 1, 1)

    request = UseCardRequest(
        user=P1,
        name=SLASH,
        materials=(red_card,),
        targets=(P2,),
        source_skill=WUSHENG,
        source_instance=1,
        reason="standard_military.basic/use-Slash:杀",
    )
    space = generate_play_actions(rules, P1)
    assert tuple(space.iter_actions()) == (EndPlay(P1), request)
    label = describe_play_action(rules, request)
    assert label.startswith("武圣：将") and "当【杀】使用" in label and "seat-2" in label

    execution = drive(runtime, use_card(rules, request))
    outcome = execution.outcome
    assert isinstance(outcome, BasicUseOutcome)
    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.committed.logical.name == SLASH
    assert outcome.committed.logical.materials == (red_card,)
    assert outcome.committed.logical.operation is CardOperation.USE
    assert outcome.committed.logical.virtual
    assert outcome.committed.logical.source_skill == WUSHENG
    assert outcome.committed.logical.source_instance == 1
    assert outcome.damage is not None and outcome.damage.dealt == 1
    assert state.players[P2].health == 3
    assert state.hand(P1) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (red_card,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert _mark_value(state.marks, P1, "slash_used") == 1
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    committed = next(event for event in events if event.timing == "card_committed")
    assert committed.source_skill == WUSHENG and committed.source_card is None
    assert committed.payload["name"] == SLASH
    assert committed.payload["materials"] == [int(red_card)]
    assert committed.payload["virtual"] is True
    assert not [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == WUSHENG
    ]
    assert state.invariant_violations() == []


def test_wusheng_converted_normal_slash_uses_virtual_name_for_armor_invalidation() -> None:
    runtime, rules, _recorder, ids = _runtime(
        {1: (PEACH,), 2: ()}, seats=(1, 2), triggers=_book(GuanYu)
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, WUSHENG))
    _equip(state, P2, VINE_ARMOR)
    red_card = ids[1][0]
    enter_play(runtime, 1, 1)
    request = UseCardRequest(
        user=P1,
        name=SLASH,
        materials=(red_card,),
        targets=(P2,),
        source_skill=WUSHENG,
        source_instance=1,
        reason="standard_military.basic/use-Slash:杀",
    )

    execution = drive(runtime, use_card(rules, request))

    outcome = execution.outcome
    assert isinstance(outcome, BasicUseOutcome)
    assert outcome.status is BasicUseStatus.INVALIDATED
    assert outcome.invalidated_by == VINE_ARMOR
    assert outcome.damage is None and outcome.response is None
    assert state.players[P2].health == 4
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (red_card,)


def test_wusheng_request_for_non_red_material_is_rejected_before_commit() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (WINE,), 2: ()}, seats=(1, 2), triggers=_book(GuanYu)
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, WUSHENG))
    black_card = ids[1][0]
    enter_play(runtime, 1, 1)
    before = state.snapshot()
    initial_records = len(recorder.records)
    request = UseCardRequest(
        user=P1,
        name=SLASH,
        materials=(black_card,),
        targets=(P2,),
        source_skill=WUSHENG,
        source_instance=1,
        reason="standard_military.basic/use-Slash:杀",
    )

    with pytest.raises(BasicRuleViolation, match="not a currently offered view-as use"):
        drive(runtime, use_card(rules, request))
    assert state.snapshot() == before and len(recorder.records) == initial_records
    assert state.hand(P1) == (black_card,)

    missing_instance = UseCardRequest(
        user=P1,
        name=SLASH,
        materials=(black_card,),
        targets=(P2,),
        source_skill=WUSHENG,
        source_instance=None,
        reason="standard_military.basic/use-Slash:杀",
    )
    with pytest.raises(BasicRuleViolation, match="needs both source_skill and source_instance"):
        drive(runtime, use_card(rules, missing_instance))
    assert state.snapshot() == before and len(recorder.records) == initial_records
