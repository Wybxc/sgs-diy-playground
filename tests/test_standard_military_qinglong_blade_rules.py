"""Production rule-layer tests for the 青龙偃月刀 follow-up Slash effect."""

from __future__ import annotations

from typing import Any

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import DamageNature
from sgs.rules.standard_military.basic import (
    EVADE,
    PEACH,
    SLASH,
    BasicCardRules,
    BasicUseOutcome,
    BasicUseStatus,
)
from sgs.rules.standard_military.equipment import (
    QINGLONG,
    EquipmentCardRules,
    EquipUseStatus,
)
from sgs.rules.standard_military.geometry import (
    EquipmentGeometryError,
    candidate_attack_range,
    equipped_production_weapon,
    equipped_weapon,
)
from sgs.rules.standard_military.tricks import (
    BORROW_SWORD,
    TrickCardRules,
    TrickUseStatus,
)
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
QINGLONG_REASON = "standard_military.weapon/qinglong_blade"
EVADE_REASON = "standard_military.basic/evade"
BORROW_SLASH_REASON = "standard_military.tricks/borrow_sword_slash"


class QinglongResponder:
    """Script answers for P1's optional 青龙偃月刀 follow-up Slash choice."""

    def __init__(self, *, accept: bool = True, choices: tuple[int, ...] = ()) -> None:
        self.accept = accept
        self.choices = list(choices)
        self.asked: list[tuple[PlayerId, str]] = []
        self.labels: list[tuple[str, ...]] = []

    def __call__(
        self, observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        reason = request.context.reason
        assert reason == QINGLONG_REASON
        assert view.kind == "optional" and len(view.children) == 1
        child = view.children[0]
        assert child.kind == "options" and child.options
        self.asked.append((observation.observer, reason))
        self.labels.append(tuple(option.label for option in child.options))
        if not self.accept:
            return Selection("none")
        index = self.choices.pop(0) if self.choices else 0
        return Selection("some", items=(pick(child.options[index].handle),))


def _runtime(
    hands: dict[int, tuple[str, ...]],
    *,
    responder: QinglongResponder | None = None,
    seats: tuple[int, ...] = (1, 2),
) -> tuple[Any, BasicCardRules, Any, dict[int, list[CardId]]]:
    policies: dict[PlayerId, ScriptedPolicy] | None = None
    if responder is not None:
        policies = {P1: ScriptedPolicy(responder)}
    return _basic_runtime(hands, policies=policies, seats=seats)


def _equip(state: GameState, player: PlayerId, name: str = QINGLONG) -> CardId:
    card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return card


def _decisions(recorder: Any) -> list[DecisionRecord]:
    return [record for record in recorder.records if isinstance(record, DecisionRecord)]


def test_production_geometry_and_equipment_accept_qinglong_blade_profile() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (QINGLONG, PEACH)})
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
    assert profile.name == QINGLONG and profile.attack_range == 3
    assert not profile.ignores_slash_limit
    assert not profile.ignores_target_armor
    assert not profile.changes_normal_slash_to_fire
    assert not profile.forces_damage_after_evade
    assert profile.follow_up_slash_on_evade
    assert candidate_attack_range(state, P1).attack_range == 3
    with pytest.raises(EquipmentGeometryError, match="outside the implemented candidate subset"):
        equipped_weapon(state, P1)
    assert rules is not None


def test_qinglong_blade_accepts_and_deals_damage_with_a_second_hands_slash() -> None:
    responder = QinglongResponder(accept=True)
    runtime, rules, recorder, ids = _runtime({1: (SLASH, SLASH), 2: (EVADE,)}, responder=responder)
    state = runtime.state
    first_slash, second_slash = ids[1]
    evade = ids[2][0]
    weapon = _equip(state, P1)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, first_slash, P2))

    assert outcome.status is BasicUseStatus.EVADED and outcome.evaded
    assert outcome.response is not None
    assert outcome.response.logical.materials == (evade,)
    follow_up = outcome.follow_up_slash
    assert follow_up is not None and isinstance(follow_up, BasicUseOutcome)
    assert follow_up.status is BasicUseStatus.DAMAGED
    assert follow_up.user == P1 and follow_up.targets == (P2,)
    assert not follow_up.evaded and follow_up.response is None
    assert follow_up.follow_up_slash is None
    damage = follow_up.damage
    assert damage is not None
    assert (damage.requested, damage.dealt, damage.nature) == (1, 1, DamageNature.NORMAL)
    assert (damage.hp_before, damage.hp_after_resolution) == (4, 3)
    assert state.players[P2].health == 3 and state.players[P1].health == 4
    assert state.hand(P1) == () and state.hand(P2) == ()
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == (weapon,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (evade, second_slash, first_slash)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert responder.asked == [(P1, QINGLONG_REASON)]
    assert len(responder.labels) == 1 and responder.labels[0][0].startswith("使用「杀」")
    assert [(record.player, record.context) for record in _decisions(recorder)] == [
        (P2, EVADE_REASON),
        (P1, QINGLONG_REASON),
    ]
    assert state.invariant_violations() == []


def test_qinglong_blade_decline_keeps_second_slash_and_deals_no_damage() -> None:
    responder = QinglongResponder(accept=False)
    runtime, rules, recorder, ids = _runtime({1: (SLASH, SLASH), 2: (EVADE,)}, responder=responder)
    state = runtime.state
    first_slash, second_slash = ids[1]
    evade = ids[2][0]
    _equip(state, P1)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, first_slash, P2))

    assert outcome.status is BasicUseStatus.EVADED and outcome.follow_up_slash is None
    assert state.players[P2].health == 4
    assert state.hand(P1) == (second_slash,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (evade, first_slash)
    assert responder.asked == [(P1, QINGLONG_REASON)]
    qinglong_decisions = [
        record for record in _decisions(recorder) if record.context == QINGLONG_REASON
    ]
    assert len(qinglong_decisions) == 1
    assert qinglong_decisions[0].player == P1
    assert qinglong_decisions[0].selected == Selection("none")
    assert qinglong_decisions[0].accepted


def test_qinglong_blade_is_not_offered_without_another_slash_in_hand() -> None:
    responder = QinglongResponder(accept=True)
    runtime, rules, _recorder, ids = _runtime({1: (SLASH,), 2: (EVADE,)}, responder=responder)
    state = runtime.state
    (slash,) = ids[1]
    evade = ids[2][0]
    _equip(state, P1)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.EVADED and outcome.follow_up_slash is None
    assert state.players[P2].health == 4
    assert state.hand(P1) == () and state.hand(P2) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (evade, slash)
    assert responder.asked == []


def test_qinglong_blade_does_not_trigger_when_slash_damage_is_not_evaded() -> None:
    responder = QinglongResponder(accept=True)
    runtime, rules, _recorder, ids = _runtime({1: (SLASH, SLASH), 2: ()}, responder=responder)
    state = runtime.state
    first_slash, second_slash = ids[1]
    _equip(state, P1)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, first_slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.follow_up_slash is None
    assert state.players[P2].health == 3
    assert state.hand(P1) == (second_slash,)
    assert responder.asked == []


def test_qinglong_blade_follow_up_can_itself_trigger_after_a_second_evade() -> None:
    responder = QinglongResponder(accept=True, choices=(0, 0))
    runtime, rules, _recorder, ids = _runtime(
        {1: (SLASH, SLASH, SLASH), 2: (EVADE, EVADE)}, responder=responder
    )
    state = runtime.state
    first_slash, second_slash, third_slash = ids[1]
    first_evade, second_evade = ids[2]
    _equip(state, P1)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, first_slash, P2))

    assert outcome.status is BasicUseStatus.EVADED
    inner = outcome.follow_up_slash
    assert inner is not None and inner.status is BasicUseStatus.EVADED
    assert inner.response is not None and inner.response.logical.materials == (second_evade,)
    assert inner.damage is None
    final = inner.follow_up_slash
    assert final is not None and final.status is BasicUseStatus.DAMAGED
    assert final.damage is not None and final.damage.dealt == 1
    assert state.players[P2].health == 3
    assert state.hand(P1) == () and state.hand(P2) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        first_evade,
        second_evade,
        third_slash,
        second_slash,
        first_slash,
    )
    assert responder.asked == [(P1, QINGLONG_REASON), (P1, QINGLONG_REASON)]
    assert state.invariant_violations() == []


def test_borrow_sword_forced_slash_can_trigger_qinglong_blade_follow_up() -> None:
    runtime, _basic, _recorder, ids = _runtime(
        {1: (BORROW_SWORD,), 2: (SLASH, SLASH), 3: (EVADE,)},
        seats=(1, 2, 3),
    )
    state = runtime.state
    borrow = ids[1][0]
    _equip(state, P2)
    rules = TrickCardRules(runtime)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_borrow_sword(P1, borrow, P2, P3))

    assert outcome.status is TrickUseStatus.RESOLVED
    forced = outcome.slash
    assert forced is not None and forced.evaded and forced.damage is None
    follow_up = forced.follow_up_slash
    assert follow_up is not None and follow_up.status is BasicUseStatus.DAMAGED
    assert follow_up.damage is not None and follow_up.damage.dealt == 1
    assert state.players[P3].health == 3
    assert state.hand(P1) == () and state.hand(P2) == () and state.hand(P3) == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []
