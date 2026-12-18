"""Unit tests for the read-only RuleQuery seat geometry slice."""

from __future__ import annotations

import pytest

from sgs.contracts.ids import PlayerId
from sgs.rules.domain import BASE_ATTACK_RANGE, RuleQuery, RuleViolation
from sgs.rules.standard_military.basic import BasicCardRules, BasicRuleViolation, seat_distance
from tests.test_standard_military_basic_rules import _runtime

P1, P2, P3, P4, P5 = (
    PlayerId(1),
    PlayerId(2),
    PlayerId(3),
    PlayerId(4),
    PlayerId(99),
)


def test_rule_query_living_order_follows_seats_wraps_from_start_and_skips_dead() -> None:
    runtime, rules, _recorder, _ids = _runtime({}, seats=(1, 2, 3, 4))
    state = runtime.state
    query = rules.context.queries

    assert query.living_order() == (P1, P2, P3, P4)
    assert query.living_order(start=P3) == (P3, P4, P1, P2)
    assert query == RuleQuery(state)

    state.players[P2].alive = False
    assert query.living_order() == (P1, P3, P4)
    assert query.living_order(start=P4) == (P4, P1, P3)
    for bad in (P2, P5):
        with pytest.raises(RuleViolation, match="living order needs a living player as start"):
            query.living_order(start=bad)


def test_rule_query_distance_uses_living_circle_and_rejects_invalid_pairs() -> None:
    runtime, rules, _recorder, _ids = _runtime({}, seats=(1, 2, 3, 4))
    state = runtime.state
    query = rules.context.queries

    assert query.distance(P1, P2) == 1
    assert query.distance(P1, P3) == 2
    assert query.distance(P1, P4) == 1
    assert query.distance(P4, P2) == 2

    state.players[P2].alive = False
    assert query.distance(P1, P3) == 1
    assert query.distance(P3, P4) == 1

    with pytest.raises(RuleViolation, match="distance from a player to themself"):
        query.distance(P1, P1)
    with pytest.raises(RuleViolation, match="distance needs two living players"):
        query.distance(P1, P2)
    with pytest.raises(RuleViolation, match="distance needs two living players"):
        query.distance(P1, P5)


def test_rule_query_base_attack_range_and_in_range() -> None:
    runtime, rules, _recorder, _ids = _runtime({}, seats=(1, 2, 3, 4))
    state = runtime.state
    query = rules.context.queries

    assert BASE_ATTACK_RANGE == 1
    assert query.attack_range(P1) == BASE_ATTACK_RANGE
    assert query.in_attack_range(P1, P2) is True
    assert query.in_attack_range(P1, P4) is True
    assert query.in_attack_range(P1, P3) is False

    state.players[P2].alive = False
    assert query.in_attack_range(P1, P3) is True

    for bad in (P2, P5):
        with pytest.raises(RuleViolation, match="attack range needs a living player"):
            query.attack_range(bad)


def test_rule_query_shared_view_reads_live_state_and_basic_wrapper_keeps_type() -> None:
    runtime, rules, _recorder, _ids = _runtime({}, seats=(1, 2, 3, 4))
    state = runtime.state
    basic = BasicCardRules(runtime)
    assert basic.context.queries == rules.context.queries == RuleQuery(state)

    state.players[P2].alive = False
    assert basic.context.queries.living_order(start=P3) == (P3, P4, P1)
    assert seat_distance(state, P1, P3) == 1
    with pytest.raises(BasicRuleViolation, match="distance needs two living players"):
        seat_distance(state, P1, P2)
