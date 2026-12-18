"""Production rule-layer tests for 方天画戟 multi-target Slash use."""

from __future__ import annotations

from typing import Any

import pytest

from sgs.contracts.choice import ChoiceView, Selection
from sgs.contracts.ids import CardEffectId, CardId, CardUseId, PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import EventRecord
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import CardOperation
from sgs.rules.standard_military.actions import (
    EndPlay,
    describe_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.basic import (
    EVADE,
    PEACH,
    SLASH,
    WINE,
    BasicCardRules,
    BasicRuleViolation,
    BasicUseStatus,
    MultiTargetSlashOutcome,
)
from sgs.rules.standard_military.equipment import (
    CIXIONG,
    FANGTIAN,
    EquipmentCardRules,
    EquipUseStatus,
)
from sgs.rules.standard_military.geometry import (
    EquipmentGeometryError,
    candidate_attack_range,
    equipped_production_weapon,
    equipped_weapon,
)
from sgs.rules.standard_military.usage import UseCardRequest
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime

P1, P2, P3, P4, P5 = PlayerId(1), PlayerId(2), PlayerId(3), PlayerId(4), PlayerId(5)


def _runtime(
    hands: dict[int, tuple[str, ...]],
    *,
    seats: tuple[int, ...] = (1, 2, 3, 4),
) -> tuple[Any, BasicCardRules, Any, dict[int, list[CardId]]]:
    return _basic_runtime(hands, seats=seats)


def _equip(state: GameState, player: PlayerId, name: str = FANGTIAN) -> CardId:
    card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return card


def _decline(
    _observation: Observation, _request: DecisionRequest, _choice: ChoiceView
) -> Selection:
    return Selection("none")


def test_production_geometry_and_equipment_accept_fangtian_halberd_profile() -> None:
    runtime, _rules, _recorder, ids = _runtime({1: (FANGTIAN, PEACH)})
    state = runtime.state
    weapon, peach = ids[1]
    enter_play(runtime, 1, 1)
    equip_rules = EquipmentCardRules(runtime)

    outcome = drive(runtime, equip_rules.use_equip(P1, weapon))

    assert outcome.status is EquipUseStatus.EQUIPPED
    assert outcome.equipped == weapon
    assert state.hand(P1) == (peach,)
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == (weapon,)
    profile = equipped_production_weapon(state, P1)
    assert profile is not None
    assert profile.name == FANGTIAN and profile.attack_range == 4
    assert profile.extra_slash_targets == 2
    assert not profile.ignores_slash_limit
    assert not profile.empty_hand_slash_bonus
    assert not profile.ignores_target_armor
    assert not profile.changes_normal_slash_to_fire
    assert not profile.forces_damage_after_evade
    assert not profile.follow_up_slash_on_evade
    assert not profile.sex_difference_choice
    assert candidate_attack_range(state, P1).attack_range == 4
    with pytest.raises(EquipmentGeometryError, match="outside the implemented candidate subset"):
        equipped_weapon(state, P1)


def test_action_space_offers_every_combination_only_when_slash_is_last_hand_card() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (SLASH,), 2: (), 3: (), 4: ()})
    state = runtime.state
    slash = ids[1][0]
    _equip(state, P1)
    enter_play(runtime, 1, 1)

    actions = tuple(generate_play_actions(rules, P1))
    slash_actions = [
        action for action in actions if isinstance(action, UseCardRequest) and action.name == SLASH
    ]

    assert slash_actions and all(action.materials == (slash,) for action in slash_actions)
    assert [action.targets for action in slash_actions] == [
        (P2,),
        (P3,),
        (P4,),
        (P2, P3),
        (P2, P4),
        (P3, P4),
        (P2, P3, P4),
    ]
    labels = [describe_play_action(rules, action) for action in slash_actions]
    assert labels[0].endswith("seat-2")
    assert labels[-1].endswith("seat-2、seat-3、seat-4")
    assert isinstance(actions[0], EndPlay)

    second_runtime, second_rules, _recorder, second_ids = _runtime(
        {1: (SLASH, PEACH), 2: (), 3: (), 4: ()}
    )
    second_state = second_runtime.state
    _equip(second_state, P1)
    enter_play(second_runtime, 1, 1)
    second_actions = [
        action
        for action in generate_play_actions(second_rules, P1)
        if isinstance(action, UseCardRequest) and action.name == SLASH
    ]
    assert all(action.materials == (second_ids[1][0],) for action in second_actions)
    assert [action.targets for action in second_actions] == [(P2,), (P3,), (P4,)]


def test_multi_target_slash_resolves_each_target_with_one_use_identity() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH,), 2: (EVADE,), 3: (PEACH,), 4: (EVADE,)})
    state = runtime.state
    slash = ids[1][0]
    evade2 = ids[2][0]
    evade4 = ids[4][0]
    _equip(state, P1)
    enter_play(runtime, 1, 1)
    ledger = rules.context.card_uses

    outcome = drive(runtime, rules.use_slash_targets(P1, slash, (P2, P3, P4)))

    assert isinstance(outcome, MultiTargetSlashOutcome)
    assert outcome.targets == (P2, P3, P4)
    assert outcome.committed.logical.name == SLASH
    assert outcome.committed.logical.operation is CardOperation.USE
    assert outcome.committed.logical.materials == (slash,)
    assert outcome.use.user == P1 and outcome.use.targets == (P2, P3, P4)
    assert outcome.use.logical == outcome.committed.logical
    assert tuple(effect.order for effect in outcome.effects) == (0, 1, 2)
    assert tuple(effect.target for effect in outcome.effects) == (P2, P3, P4)
    assert all(effect.use == outcome.use.id for effect in outcome.effects)
    assert all(not ledger.is_pending(effect) for effect in outcome.effects)
    assert [effect.id for effect in outcome.effects] == [
        CardEffectId(1),
        CardEffectId(2),
        CardEffectId(3),
    ]
    assert outcome.use.id == CardUseId(1)
    results = outcome.results
    assert [result.status for result in results] == [
        BasicUseStatus.EVADED,
        BasicUseStatus.DAMAGED,
        BasicUseStatus.EVADED,
    ]
    assert [result.targets for result in results] == [(P2,), (P3,), (P4,)]
    assert [result.effects for result in results] == [
        (outcome.effects[0],),
        (outcome.effects[1],),
        (outcome.effects[2],),
    ]
    assert results[0].response is not None and results[0].response.logical.materials == (evade2,)
    assert results[1].damage is not None and results[1].damage.dealt == 1
    assert results[2].response is not None and results[2].response.logical.materials == (evade4,)
    assert results[1].response is None
    assert (state.players[P2].health, state.players[P3].health, state.players[P4].health) == (
        4,
        3,
        4,
    )
    assert state.hand(P1) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (evade2, evade4, slash)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert ledger.use(outcome.use.id) == outcome.use
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    damage_after = [event for event in events if event.timing == "damage.after"]
    assert len(damage_after) == 1
    assert damage_after[0].targets == (P3,)
    assert state.invariant_violations() == []


def test_multi_target_slash_applies_armed_wine_bonus_to_every_target() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (WINE, SLASH), 2: (), 3: ()}, seats=(1, 2, 3))
    state = runtime.state
    wine, slash = ids[1]
    _equip(state, P1)
    enter_play(runtime, 1, 1)

    armed = drive(runtime, rules.use_wine(P1, wine))
    assert armed.status is BasicUseStatus.WINE_ARMED
    assert state.hand(P1) == (slash,)

    outcome = drive(runtime, rules.use_slash_targets(P1, slash, (P2, P3)))

    assert outcome.targets == (P2, P3)
    assert all(result.status is BasicUseStatus.DAMAGED for result in outcome.results)
    for result in outcome.results:
        assert result.wine_bonus == 1
        assert result.damage is not None
        assert (result.damage.requested, result.damage.dealt) == (2, 2)
    assert (state.players[P2].health, state.players[P3].health) == (2, 2)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (wine, slash)
    assert state.invariant_violations() == []


def test_multi_target_requests_fail_before_commit_without_eligible_weapon_or_last_card() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH, PEACH), 2: (), 3: (), 4: ()})
    state = runtime.state
    slash = ids[1][0]
    _equip(state, P1)
    enter_play(runtime, 1, 1)
    before = state.snapshot()
    records = len(recorder.records)

    with pytest.raises(BasicRuleViolation, match="方天画戟 last-hand-card"):
        drive(runtime, rules.use_slash_targets(P1, slash, (P2, P3)))
    assert state.snapshot() == before and len(recorder.records) == records

    no_weapon_runtime, no_weapon_rules, no_weapon_recorder, no_weapon_ids = _runtime(
        {1: (SLASH,), 2: (), 3: ()}, seats=(1, 2, 3)
    )
    no_weapon_state = no_weapon_runtime.state
    enter_play(no_weapon_runtime, 1, 1)
    no_weapon_before = no_weapon_state.snapshot()
    no_weapon_records = len(no_weapon_recorder.records)
    with pytest.raises(BasicRuleViolation, match="方天画戟 last-hand-card"):
        drive(
            no_weapon_runtime,
            no_weapon_rules.use_slash_targets(P1, no_weapon_ids[1][0], (P2, P3)),
        )
    assert no_weapon_state.snapshot() == no_weapon_before
    assert len(no_weapon_recorder.records) == no_weapon_records

    cixiong_runtime, cixiong_rules, _cixiong_recorder, cixiong_ids = _runtime(
        {1: (SLASH,), 2: (), 3: ()}, seats=(1, 2, 3)
    )
    cixiong_state = cixiong_runtime.state
    _equip(cixiong_state, P1, CIXIONG)
    enter_play(cixiong_runtime, 1, 1)
    with pytest.raises(BasicRuleViolation, match="方天画戟 last-hand-card"):
        drive(
            cixiong_runtime,
            cixiong_rules.use_slash_targets(P1, cixiong_ids[1][0], (P2, P3)),
        )


def test_multi_target_requests_require_action_order_and_target_limit() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH,), 2: (), 3: ()}, seats=(1, 2, 3))
    state = runtime.state
    slash = ids[1][0]
    _equip(state, P1)
    enter_play(runtime, 1, 1)
    before = state.snapshot()
    records = len(recorder.records)

    with pytest.raises(BasicRuleViolation, match="action order"):
        drive(runtime, rules.use_slash_targets(P1, slash, (P3, P2)))
    assert state.snapshot() == before and len(recorder.records) == records

    five_runtime, five_rules, five_recorder, five_ids = _runtime(
        {1: (SLASH,), 2: (), 3: (), 4: (), 5: ()}, seats=(1, 2, 3, 4, 5)
    )
    five_state = five_runtime.state
    five_slash = five_ids[1][0]
    _equip(five_state, P1)
    enter_play(five_runtime, 1, 1)
    five_before = five_state.snapshot()
    five_records = len(five_recorder.records)

    with pytest.raises(BasicRuleViolation, match="at most 3 players"):
        drive(five_runtime, five_rules.use_slash_targets(P1, five_slash, (P2, P3, P4, P5)))
    assert five_state.snapshot() == five_before and len(five_recorder.records) == five_records


def test_single_target_slash_still_allows_declining_or_ignoring_multi_when_last_card() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (SLASH,), 2: (EVADE,), 3: ()}, seats=(1, 2, 3))
    state = runtime.state
    slash = ids[1][0]
    _equip(state, P1)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P3))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.use.targets == (P3,)
    assert state.players[P3].health == 3
    assert state.invariant_violations() == []
