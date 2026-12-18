"""Production rule-layer tests for the 寒冰剑 optional damage-prevention effect."""

from __future__ import annotations

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import describe
from sgs.rules.standard_military.basic import (
    EVADE,
    PEACH,
    SLASH,
    WINE,
    BasicCardRules,
    BasicUseStatus,
)
from sgs.rules.standard_military.play import CHAIN_KEY, CHAIN_NAMESPACE, is_chained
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
HANBING = "寒冰剑"
SILVER_LION = "白银狮子"
HANBING_REASON = "standard_military.weapon/hanbing_sword"
HANBING_CHOICE_REASON = "standard_military.weapon/hanbing_sword_choice"


class HanbingResponder:
    """Script 寒冰剑 confirm/choose answers for the attacking player."""

    def __init__(self, *, accept: bool, choices: tuple[int, ...] = ()) -> None:
        self.accept = accept
        self.choices = list(choices)
        self.asked: list[tuple[PlayerId, str]] = []
        self.views: list[ChoiceView] = []

    def __call__(
        self, observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        reason = request.context.reason
        assert observation.observer == P1
        self.asked.append((observation.observer, reason))
        self.views.append(view)
        assert view.kind == "options"
        if reason == HANBING_REASON:
            assert [option.label for option in view.options] == ["发动寒冰剑", "不发动"]
            return pick(view.options[0 if self.accept else 1].handle)
        assert reason == HANBING_CHOICE_REASON
        index = self.choices.pop(0) if self.choices else 0
        return pick(view.options[index].handle)


def _runtime(
    hands: dict[int, tuple[str, ...]],
    *,
    responder: HanbingResponder | None = None,
    seats: tuple[int, ...] = (1, 2),
) -> tuple[GameRuntime, BasicCardRules, MemoryRecorder, dict[int, list[CardId]]]:
    policies: dict[PlayerId, ScriptedPolicy] | None = None
    if responder is not None:
        policies = {P1: ScriptedPolicy(responder)}
    return _basic_runtime(hands, policies=policies, seats=seats)


def _equip_from_deck(state: GameState, player: PlayerId, name: str) -> CardId:
    card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return card


def _decisions(recorder: MemoryRecorder) -> list[DecisionRecord]:
    return [record for record in recorder.records if isinstance(record, DecisionRecord)]


def test_hanbing_sword_prevents_damage_and_discards_two_hand_cards_sequentially() -> None:
    responder = HanbingResponder(accept=True)
    runtime, rules, recorder, ids = _runtime({1: (SLASH,), 2: (PEACH, WINE)}, responder=responder)
    state = runtime.state
    slash = ids[1][0]
    first, second = ids[2]
    _equip_from_deck(state, P1, HANBING)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.PREVENTED
    assert outcome.damage is None and outcome.prevented_by == HANBING
    assert outcome.discarded_cards == (first, second)
    assert state.players[P2].health == 4
    assert state.hand(P2) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (first, second, slash)
    assert responder.asked == [
        (P1, HANBING_REASON),
        (P1, HANBING_CHOICE_REASON),
        (P1, HANBING_CHOICE_REASON),
    ]
    for choice_view in responder.views[1:]:
        assert all(option.label == "目标的一张暗置手牌" for option in choice_view.options)
    assert [record.context for record in _decisions(recorder)] == [
        HANBING_REASON,
        HANBING_CHOICE_REASON,
        HANBING_CHOICE_REASON,
    ]


def test_hanbing_sword_can_choose_equipment_then_hand_and_triggers_silver_lion_recovery() -> None:
    responder = HanbingResponder(accept=True, choices=(1, 0))
    runtime, rules, _recorder, ids = _runtime({1: (SLASH,), 2: (PEACH,)}, responder=responder)
    state = runtime.state
    slash = ids[1][0]
    peach = ids[2][0]
    _equip_from_deck(state, P1, HANBING)
    lion = _equip_from_deck(state, P2, SILVER_LION)
    runtime.change_health(P2, -2, reason="test setup: wounded target")
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.PREVENTED
    assert outcome.damage is None and outcome.prevented_by == HANBING
    assert outcome.discarded_cards == (lion, peach)
    assert outcome.recovery is not None
    assert (outcome.recovery.target, outcome.recovery.recovered) == (P2, 1)
    assert state.players[P2].health == 3
    assert state.hand(P2) == () and state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == ()
    assert responder.views[1].options[0].label == "目标的一张暗置手牌"
    assert responder.views[1].options[1].label == f"装备区：{describe(state.cards[lion])}"
    assert len(responder.views[2].options) == 1


def test_hanbing_sword_discards_only_one_card_when_target_has_one() -> None:
    responder = HanbingResponder(accept=True)
    runtime, rules, _recorder, ids = _runtime({1: (SLASH,), 2: (PEACH,)}, responder=responder)
    state = runtime.state
    slash = ids[1][0]
    peach = ids[2][0]
    _equip_from_deck(state, P1, HANBING)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.PREVENTED
    assert outcome.discarded_cards == (peach,)
    assert state.players[P2].health == 4
    assert responder.asked == [(P1, HANBING_REASON), (P1, HANBING_CHOICE_REASON)]


def test_hanbing_sword_decline_deals_normal_damage_and_keeps_target_cards() -> None:
    responder = HanbingResponder(accept=False)
    runtime, rules, _recorder, ids = _runtime({1: (SLASH,), 2: (PEACH, WINE)}, responder=responder)
    state = runtime.state
    slash = ids[1][0]
    _equip_from_deck(state, P1, HANBING)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.damage is not None and outcome.damage.dealt == 1
    assert outcome.prevented_by is None and outcome.discarded_cards == ()
    assert state.players[P2].health == 3
    assert state.hand(P2) == tuple(ids[2])
    assert responder.asked == [(P1, HANBING_REASON)]


def test_hanbing_sword_does_not_ask_for_handless_and_cardless_target_or_after_evade() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH,)})
    state = runtime.state
    slash = ids[1][0]
    _equip_from_deck(state, P1, HANBING)
    enter_play(runtime, 1, 1)

    empty = drive(runtime, rules.use_slash(P1, slash, P2))

    assert empty.status is BasicUseStatus.DAMAGED
    assert empty.damage is not None and empty.damage.dealt == 1
    assert empty.prevented_by is None
    assert _decisions(recorder) == []

    responder = HanbingResponder(accept=True)
    runtime2, rules2, _recorder2, ids2 = _runtime(
        {1: (SLASH,), 2: (EVADE, PEACH)}, responder=responder
    )
    state2 = runtime2.state
    slash2 = ids2[1][0]
    _equip_from_deck(state2, P1, HANBING)
    enter_play(runtime2, 1, 1)

    evaded = drive(runtime2, rules2.use_slash(P1, slash2, P2))

    assert evaded.status is BasicUseStatus.EVADED
    assert evaded.prevented_by is None and evaded.damage is None
    assert state2.hand(P2) == (ids2[2][1],)
    assert responder.asked == []


def test_hanbing_sword_prevention_stops_chained_damage_and_keeps_chain_marks() -> None:
    responder = HanbingResponder(accept=True)
    runtime, rules, _recorder, ids = _runtime(
        {1: (SLASH,), 2: (PEACH,), 3: ()}, responder=responder, seats=(1, 2, 3)
    )
    state = runtime.state
    slash = ids[1][0]
    _equip_from_deck(state, P1, HANBING)
    runtime.set_mark(P2, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    runtime.set_mark(P3, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.PREVENTED
    assert outcome.damage is None
    assert state.players[P2].health == 4 and state.players[P3].health == 4
    assert is_chained(state, P2) and is_chained(state, P3)


def test_borrow_sword_forced_slash_uses_attacker_hanbing_sword_prevention() -> None:
    runtime, rules, _recorder, ids, responder = _borrow_runtime({1: (BORROW_SWORD,), 2: (), 3: ()})
    state = runtime.state
    borrow = ids[1][0]
    slash = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == SLASH
    )
    victim_card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == PEACH
    )
    state.move_cards((slash,), ZoneRef(ZoneKind.HAND, P2))
    state.move_cards((victim_card,), ZoneRef(ZoneKind.HAND, P3))
    _borrow_equip(state, P2, HANBING)
    responder.slash_script.append((P2, slash))
    responder.hanbing_answers.append(True)
    responder.hanbing_choice_indexes.append(0)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_borrow_sword(P1, borrow, P2, P3))

    forced = outcome.slash
    assert forced is not None
    assert forced.damage is None and forced.prevented_by == HANBING
    assert forced.discarded_cards == (victim_card,)
    assert state.players[P3].health == 4
    assert state.hand(P3) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (victim_card, slash, borrow)
    assert (P2, HANBING_REASON) in responder.asked
    assert (P2, HANBING_CHOICE_REASON) in responder.asked
