"""Production RuleQuery provider tests for shared final distance and range."""

from __future__ import annotations

from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import RuleContext, RuleQuery
from tests.test_standard_military_basic_rules import _runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)


def _move_from_deck(state: GameState, player: PlayerId, name: str) -> CardId:
    card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return card


def test_production_query_provider_exposes_final_mount_distance_and_weapon_range() -> None:
    runtime, _rules, _recorder, _ids = _runtime({}, seats=(1, 2, 3, 4))
    state = runtime.state
    query = RuleContext.wrap(runtime).queries
    assert query.attack_range(P1) == 1
    assert query.distance(P1, P3) == 2

    _move_from_deck(state, P1, "麒麟弓")
    _move_from_deck(state, P1, "赤兔")
    assert query.attack_range(P1) == 5
    assert query.distance(P1, P3) == 1

    _move_from_deck(state, P3, "的卢")
    assert query.distance(P1, P3) == 2

    base = RuleQuery(state)
    assert base.attack_range(P1) == 1
    assert base.distance(P1, P3) == 2


def test_production_query_in_attack_range_combines_mounts_and_range() -> None:
    runtime, rules, _recorder, _ids = _runtime({}, seats=(1, 2, 3, 4, 5, 6))
    state = runtime.state
    query = rules.context.queries
    target = PlayerId(4)

    assert query.distance(P1, target) == 3
    assert query.in_attack_range(P1, target) is False

    _move_from_deck(state, P1, "麒麟弓")
    _move_from_deck(state, P1, "赤兔")
    _move_from_deck(state, target, "的卢")

    assert query.distance(P1, target) == 3
    assert query.attack_range(P1) == 5
    assert query.in_attack_range(P1, target) is True
    assert query.distance(P2, target) == 3
    assert query.in_attack_range(P2, target) is False
