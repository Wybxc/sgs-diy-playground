"""Production rule-layer tests for 吕布·无双 response-count modifiers."""

from __future__ import annotations

from typing import Any

from generals.lv_bu import WUSHUANG, LvBu
from sgs.contracts.ids import CardId, CardUseId, PlayerId
from sgs.contracts.trace import DecisionRecord
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import RuleQuery, RuleViolation
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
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
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)


def _book(*generals: type[object]) -> RuleBook:
    registry = ContentRegistry()
    package = ExtensionPackage.from_generals(
        name="test.production-wushuang",
        version="1",
        generals=generals,
    )
    registry.install(package, digest="f" * 64)
    return RuleBook(registry.resolve())


def _runtime(
    hands: dict[int, tuple[str, ...]],
    *,
    owner: PlayerId = P1,
    seats: tuple[int, ...] = (1, 2),
) -> tuple[Any, BasicCardRules, Any, dict[int, list[CardId]]]:
    runtime, _basic, recorder, ids = _basic_runtime(hands, seats=seats, triggers=_book(LvBu))
    runtime.state.players[owner].skills.append(SkillGrant(1, WUSHUANG))
    return runtime, BasicCardRules(runtime), recorder, ids


def test_wushuang_modifier_raises_slash_and_duel_response_requirements() -> None:
    runtime, rules, _recorder, _ids = _runtime({1: (), 2: ()}, seats=(1, 2, 3))
    state = runtime.state
    query = rules.context.queries

    assert query.slash_evade_count(P1) == 2
    assert query.slash_evade_count(P2) == 1
    assert query.duel_slash_count(P1) == 2
    assert query.duel_slash_count(P2) == 1

    state.players[P1].skills.append(SkillGrant(2, WUSHUANG))
    assert query.slash_evade_count(P1) == 3
    assert query.duel_slash_count(P1) == 3

    base = RuleQuery(state)
    assert base.slash_evade_count(P1) == 1
    assert base.duel_slash_count(P1) == 1
    state.players[P3].alive = False
    try:
        query.slash_evade_count(P3)
    except RuleViolation as error:
        assert "living source" in str(error)
    else:
        raise AssertionError("dead Slash source was accepted")
    try:
        query.duel_slash_count(P3)
    except RuleViolation as error:
        assert "living opponent" in str(error)
    else:
        raise AssertionError("dead Duel opponent was accepted")


def test_wushuang_slash_requires_two_consecutive_evades() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH,), 2: (EVADE, EVADE)})
    state = runtime.state
    slash = ids[1][0]
    first_evade, second_evade = ids[2]
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.EVADED
    assert outcome.evade_requirement == 2
    assert outcome.evaded is True
    assert outcome.damage is None
    assert len(outcome.responses) == 2
    assert [response.logical.materials for response in outcome.responses] == [
        (first_evade,),
        (second_evade,),
    ]
    assert [use.id for use in outcome.response_uses] == [CardUseId(2), CardUseId(3)]
    assert all(use.targets == () for use in outcome.response_uses)
    assert outcome.response == outcome.responses[0]
    assert outcome.response_use == outcome.response_uses[0]
    assert outcome.bagua is None and outcome.bagua_judgments == ()
    assert state.players[P2].health == 4
    assert state.hand(P2) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (first_evade, second_evade, slash)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert [(record.player, record.context) for record in decisions] == [
        (P2, "standard_military.basic/evade"),
        (P2, "standard_military.basic/evade"),
    ]
    assert state.invariant_violations() == []


def test_wushuang_slash_deals_damage_when_only_one_evade_is_played() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH,), 2: (EVADE, PEACH)})
    state = runtime.state
    slash = ids[1][0]
    evade, peach = ids[2]
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.evade_requirement == 2
    assert outcome.evaded is False
    assert outcome.damage is not None
    assert outcome.damage.dealt == 1
    assert [response.logical.materials for response in outcome.responses] == [(evade,)]
    assert len(outcome.response_uses) == 1
    assert outcome.response == outcome.responses[0]
    assert state.players[P2].health == 3
    assert state.hand(P2) == (peach,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (evade, slash)
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert [(record.player, record.context) for record in decisions] == [
        (P2, "standard_military.basic/evade")
    ]
    assert state.invariant_violations() == []


def test_wushuang_duel_opponent_must_play_two_slashes_then_user_faces_one() -> None:
    runtime, _basic, _recorder, ids = _runtime({1: (DUEL,), 2: (SLASH, SLASH)})
    rules = TrickCardRules(runtime)
    state = runtime.state
    duel = ids[1][0]
    first_slash, second_slash = ids[2]
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_duel(P1, duel, P2))

    assert outcome.status is TrickUseStatus.DAMAGED
    assert [(item.player, item.card) for item in outcome.duel_slashes] == [
        (P2, first_slash),
        (P2, second_slash),
    ]
    assert outcome.damage is not None and outcome.damage.dealt == 1
    assert state.players[P1].health == 3 and state.players[P2].health == 4
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        first_slash,
        second_slash,
        duel,
    )
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []


def test_wushuang_target_duel_user_needs_two_slashes_while_owner_needs_one() -> None:
    runtime, _basic, _recorder, ids = _runtime(
        {1: (DUEL, SLASH, SLASH), 2: (SLASH, SLASH)},
        owner=P2,
    )
    rules = TrickCardRules(runtime)
    state = runtime.state
    duel = ids[1][0]
    p1_first, p1_second = ids[1][1], ids[1][2]
    p2_first, p2_second = ids[2]
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_duel(P1, duel, P2))

    assert outcome.status is TrickUseStatus.DAMAGED
    assert [(item.player, item.card) for item in outcome.duel_slashes] == [
        (P2, p2_first),
        (P1, p1_first),
        (P1, p1_second),
        (P2, p2_second),
    ]
    assert outcome.damage is not None and outcome.damage.dealt == 1
    assert state.players[P1].health == 3 and state.players[P2].health == 4
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        p2_first,
        p1_first,
        p1_second,
        p2_second,
        duel,
    )
    assert state.invariant_violations() == []
