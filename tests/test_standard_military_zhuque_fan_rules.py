"""Production rule-layer tests for the 朱雀羽扇 optional nature-change effect."""

from __future__ import annotations

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import DamageNature
from sgs.rules.standard_military.basic import (
    FIRE_SLASH,
    SLASH,
    THUNDER_SLASH,
    BasicCardRules,
    BasicUseStatus,
)
from sgs.rules.standard_military.play import CHAIN_KEY, CHAIN_NAMESPACE
from sgs.rules.standard_military.tricks import BORROW_SWORD
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime
from tests.test_standard_military_borrow_sword import (
    _equip as _borrow_equip,
)
from tests.test_standard_military_borrow_sword import (
    _runtime as _borrow_runtime,
)

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
ZHUQUE = "朱雀羽扇"
VINE = "藤甲"
ZHUQUE_REASON = "standard_military.weapon/zhuque_fan"


class FanResponder:
    """Answer 朱雀羽扇 confirmations for a chosen attacker."""

    def __init__(self, *, accept: bool, expected: PlayerId = P1) -> None:
        self.accept = accept
        self.expected = expected
        self.asked: list[tuple[PlayerId, str]] = []
        self.views: list[ChoiceView] = []

    def __call__(
        self, observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert observation.observer == self.expected
        assert request.context.reason == ZHUQUE_REASON
        assert view.kind == "options"
        assert [option.label for option in view.options] == ["发动朱雀羽扇", "不发动"]
        self.asked.append((observation.observer, request.context.reason))
        self.views.append(view)
        return pick(view.options[0 if self.accept else 1].handle)


def _runtime(
    hands: dict[int, tuple[str, ...]],
    *,
    responder: FanResponder | None = None,
    seats: tuple[int, ...] = (1, 2),
) -> tuple[GameRuntime, BasicCardRules, MemoryRecorder, dict[int, list[CardId]]]:
    policies: dict[PlayerId, ScriptedPolicy] | None = None
    if responder is not None:
        policies = {responder.expected: ScriptedPolicy(responder)}
    return _basic_runtime(hands, policies=policies, seats=seats)


def _equip_from_deck(state: GameState, player: PlayerId, name: str) -> CardId:
    card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return card


def _decisions(recorder: MemoryRecorder) -> list[DecisionRecord]:
    return [record for record in recorder.records if isinstance(record, DecisionRecord)]


def test_zhuque_fan_turns_normal_slash_to_fire_against_vine_armor() -> None:
    responder = FanResponder(accept=True)
    runtime, rules, recorder, ids = _runtime({1: (SLASH,), 2: ()}, responder=responder)
    state = runtime.state
    slash = ids[1][0]
    _equip_from_deck(state, P1, ZHUQUE)
    vine = _equip_from_deck(state, P2, VINE)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.invalidated_by is None
    assert outcome.nature_changed_by == ZHUQUE
    damage = outcome.damage
    assert damage is not None
    assert (damage.dealt, damage.nature) == (2, DamageNature.FIRE)
    assert state.players[P2].health == 2
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == (vine,)
    assert responder.asked == [(P1, ZHUQUE_REASON)]
    [decision] = _decisions(recorder)
    assert decision.player == P1 and decision.context == ZHUQUE_REASON


def test_zhuque_fan_decline_keeps_normal_slash_and_vine_invalidation() -> None:
    responder = FanResponder(accept=False)
    runtime, rules, _recorder, ids = _runtime({1: (SLASH,), 2: ()}, responder=responder)
    state = runtime.state
    slash = ids[1][0]
    _equip_from_deck(state, P1, ZHUQUE)
    _equip_from_deck(state, P2, VINE)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.INVALIDATED
    assert outcome.invalidated_by == VINE
    assert outcome.nature_changed_by is None
    assert outcome.damage is None
    assert state.players[P2].health == 4
    assert responder.asked == [(P1, ZHUQUE_REASON)]


@pytest.mark.parametrize(
    ("face", "nature"),
    [(FIRE_SLASH, DamageNature.FIRE), (THUNDER_SLASH, DamageNature.THUNDER)],
)
def test_zhuque_fan_does_not_prompt_on_elemental_slashes(face: str, nature: DamageNature) -> None:
    runtime, rules, recorder, ids = _runtime({1: (face,), 2: ()})
    state = runtime.state
    slash = ids[1][0]
    _equip_from_deck(state, P1, ZHUQUE)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.nature_changed_by is None
    assert outcome.damage is not None and outcome.damage.nature is nature
    assert _decisions(recorder) == []


def test_zhuque_fan_fire_nature_propagates_through_chained_targets() -> None:
    responder = FanResponder(accept=True)
    runtime, rules, _recorder, ids = _runtime(
        {1: (SLASH,), 2: (), 3: ()}, responder=responder, seats=(1, 2, 3)
    )
    state = runtime.state
    slash = ids[1][0]
    _equip_from_deck(state, P1, ZHUQUE)
    runtime.set_mark(P2, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    runtime.set_mark(P3, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.nature_changed_by == ZHUQUE
    damage = outcome.damage
    assert damage is not None
    assert (damage.requested, damage.dealt, damage.nature) == (1, 1, DamageNature.FIRE)
    [follow_up] = damage.follow_up
    assert (follow_up.requested, follow_up.dealt, follow_up.nature) == (
        1,
        1,
        DamageNature.FIRE,
    )
    assert state.players[P2].health == 3 and state.players[P3].health == 3


def test_borrow_sword_forced_slash_uses_attacker_zhuque_fan() -> None:
    runtime, rules, _recorder, ids, responder = _borrow_runtime({1: (BORROW_SWORD,), 2: (), 3: ()})
    state = runtime.state
    borrow = ids[1][0]
    slash = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == SLASH
    )
    state.move_cards((slash,), ZoneRef(ZoneKind.HAND, P2))
    _borrow_equip(state, P2, ZHUQUE)
    _borrow_equip(state, P3, VINE)
    responder.slash_script.append((P2, slash))
    responder.zhuque_answers.append(True)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_borrow_sword(P1, borrow, P2, P3))

    forced = outcome.slash
    assert forced is not None
    assert forced.invalidated_by is None
    assert forced.nature_changed_by == ZHUQUE
    assert forced.damage is not None
    assert (forced.damage.dealt, forced.damage.nature) == (2, DamageNature.FIRE)
    assert state.players[P3].health == 2
    assert (P2, ZHUQUE_REASON) in responder.asked
