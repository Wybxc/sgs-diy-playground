"""Production rule-layer tests for 赵云·龙胆 double-direction view-as conversions."""

from __future__ import annotations

from typing import Any

from generals.zhao_yun import LONGDAN, ZhaoYun
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.trace import EventRecord
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import CardOperation
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.actions import (
    UseCardRequest,
    describe_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.basic import (
    EVADE,
    PEACH,
    SLASH,
    BasicCardRules,
    BasicUseStatus,
)
from sgs.rules.standard_military.tricks import (
    DUEL,
    TrickCardRules,
    TrickUseStatus,
)
from sgs.rules.standard_military.usage import use_card
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime

P1, P2 = PlayerId(1), PlayerId(2)


def _book(*generals: type[object]) -> RuleBook:
    registry = ContentRegistry()
    package = ExtensionPackage.from_generals(
        name="test.production-longdan",
        version="1",
        generals=generals,
    )
    registry.install(package, digest="d" * 64)
    return RuleBook(registry.resolve())


def _runtime(
    hands: dict[int, tuple[str, ...]],
    *,
    owners: tuple[PlayerId, ...] = (P1, P2),
) -> tuple[Any, BasicCardRules, Any, dict[int, list[CardId]]]:
    runtime, _basic, recorder, ids = _basic_runtime(hands, seats=(1, 2), triggers=_book(ZhaoYun))
    for owner in owners:
        runtime.state.players[owner].skills.append(SkillGrant(1, LONGDAN))
    return runtime, BasicCardRules(runtime), recorder, ids


def test_longdan_offers_evade_as_slash_in_play_phase_only() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (EVADE, SLASH), 2: ()})
    state = runtime.state
    evade, slash = ids[1]
    enter_play(runtime, 1, 1)

    actions = tuple(generate_play_actions(rules, P1).iter_actions())
    converted = [
        action
        for action in actions
        if isinstance(action, UseCardRequest)
        and action.source_skill == LONGDAN
        and action.name == SLASH
    ]
    physical = [
        action
        for action in actions
        if isinstance(action, UseCardRequest)
        and action.source_skill is None
        and action.name == SLASH
    ]
    assert len(converted) == 1 and len(physical) == 1
    assert converted[0].materials == (evade,)
    assert converted[0].source_instance == 1
    assert converted[0].targets == (P2,)
    label = describe_play_action(rules, converted[0])
    assert label.startswith("龙胆：将「闪」") and label.endswith("当【杀】使用 → seat-2")

    outcome = drive(runtime, use_card(rules, converted[0]))
    result = outcome.outcome
    assert result.status is BasicUseStatus.DAMAGED
    assert result.committed.logical.name == SLASH
    assert result.committed.logical.materials == (evade,)
    assert result.committed.logical.source_skill == LONGDAN
    assert result.committed.logical.virtual
    assert state.players[P2].health == 3
    assert state.hand(P1) == (slash,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (evade,)
    assert state.invariant_violations() == []


def test_longdan_not_offered_for_play_phase_conversion_outside_play_phase() -> None:
    runtime, _rules, _recorder, ids = _runtime({1: (EVADE,), 2: ()})
    provider = runtime.triggers.virtual_cards
    assert provider(runtime.state, P1, "play") == ()
    enter_play(runtime, 1, 1)
    offers = provider(runtime.state, P1, "play")
    assert len(offers) == 1
    assert offers[0].name == SLASH and offers[0].materials == (ids[1][0],)


def test_longdan_converts_slash_as_evade_in_slash_response() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH,), 2: (SLASH, PEACH)})
    state = runtime.state
    attacker_slash = ids[1][0]
    response_slash, peach = ids[2]
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, attacker_slash, P2))

    assert outcome.status is BasicUseStatus.EVADED
    assert outcome.response is not None
    assert outcome.response.logical.name == EVADE
    assert outcome.response.logical.operation is CardOperation.PLAY
    assert outcome.response.logical.materials == (response_slash,)
    assert outcome.response.logical.source_skill == LONGDAN
    assert outcome.response.logical.virtual
    assert state.players[P2].health == 4
    assert state.hand(P2) == (peach,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (response_slash, attacker_slash)
    commits = [
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == "card_committed"
    ]
    assert commits[-1].source_skill == LONGDAN
    assert commits[-1].payload["operation"] == "play"
    assert commits[-1].payload["name"] == EVADE
    assert state.invariant_violations() == []


def test_longdan_converts_evade_as_slash_in_duel_response() -> None:
    runtime, _basic, recorder, ids = _runtime({1: (DUEL,), 2: (EVADE, PEACH)})
    rules = TrickCardRules(runtime)
    state = runtime.state
    duel = ids[1][0]
    response_evade, peach = ids[2]
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_duel(P1, duel, P2))

    assert outcome.status is TrickUseStatus.DAMAGED
    assert len(outcome.duel_slashes) == 1
    played = outcome.duel_slashes[0]
    assert played.player == P2 and played.card == response_evade
    assert played.use.logical.name == SLASH
    assert played.use.logical.operation is CardOperation.PLAY
    assert played.use.logical.materials == (response_evade,)
    assert played.use.logical.source_skill == LONGDAN
    assert outcome.damage is not None and outcome.damage.dealt == 1
    assert state.players[P1].health == 3 and state.players[P2].health == 4
    assert state.hand(P2) == (peach,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (response_evade, duel)
    assert state.invariant_violations() == []
    commits = [
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == "card_committed"
    ]
    assert [event.source_skill for event in commits] == [None, LONGDAN]
