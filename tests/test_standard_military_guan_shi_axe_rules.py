"""Production rule-layer tests for the 贯石斧 optional forced-damage effect."""

from __future__ import annotations

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import describe
from sgs.rules.domain.cards import is_red
from sgs.rules.standard_military.basic import (
    EVADE,
    PEACH,
    SLASH,
    WINE,
    BasicCardRules,
    BasicUseStatus,
)
from sgs.rules.standard_military.tricks import BORROW_SWORD, TrickUseStatus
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
AXE = "贯石斧"
SILVER_LION = "白银狮子"
BAGUA = "八卦阵"
AXE_REASON = "standard_military.weapon/guan_shi_axe"
AXE_CHOICE_REASON = "standard_military.weapon/guan_shi_axe_choice"


class AxeResponder:
    """Script 贯石斧 confirm/choose answers for the attacking player."""

    def __init__(self, *, accept: bool, choices: tuple[int, ...] = ()) -> None:
        self.accept = accept
        self.choices = list(choices) if choices else None
        self.asked: list[tuple[PlayerId, str]] = []
        self.views: list[ChoiceView] = []

    def __call__(
        self, observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        reason = request.context.reason
        assert observation.observer == P1
        self.asked.append((observation.observer, reason))
        self.views.append(view)
        if reason == AXE_REASON:
            assert view.kind == "options"
            assert [option.label for option in view.options] == ["发动贯石斧", "不发动"]
            return pick(view.options[0 if self.accept else 1].handle)
        assert reason == AXE_CHOICE_REASON
        assert view.kind == "subset"
        indexes = self.choices if self.choices is not None else [0, 1]
        assert len(indexes) == 2 and len(set(indexes)) == 2
        return Selection(
            "list",
            items=tuple(pick(view.options[index].handle) for index in indexes),
        )


def _runtime(
    hands: dict[int, tuple[str, ...]],
    *,
    responder: AxeResponder | None = None,
) -> tuple[GameRuntime, BasicCardRules, MemoryRecorder, dict[int, list[CardId]]]:
    policies: dict[PlayerId, ScriptedPolicy] | None = None
    if responder is not None:
        policies = {P1: ScriptedPolicy(responder)}
    return _basic_runtime(hands, policies=policies)


def _equip_from_deck(state: GameState, player: PlayerId, name: str) -> CardId:
    card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return card


def _force_top(state: GameState, *, red: bool) -> CardId:
    deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    target = next(card for card in deck if is_red(state.cards[card]) == red)
    prefix = deck[: deck.index(target)]
    if prefix:
        state.move_cards(prefix, ZoneRef(ZoneKind.DISCARD))
        state.move_cards(prefix, ZoneRef(ZoneKind.DECK))
    return target


def test_guan_shi_axe_accepts_after_physical_evade_and_deals_damage() -> None:
    responder = AxeResponder(accept=True)
    runtime, rules, _recorder, ids = _runtime(
        {1: (SLASH, PEACH, WINE), 2: (EVADE,)}, responder=responder
    )
    state = runtime.state
    slash, peach, wine = ids[1]
    evade = ids[2][0]
    _equip_from_deck(state, P1, AXE)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.damage is not None and outcome.damage.dealt == 1
    assert outcome.response is not None
    assert outcome.response.logical.materials == (evade,)
    assert outcome.response_use is not None
    assert outcome.forced_by == AXE
    assert outcome.discarded_cards == (peach, wine)
    assert state.players[P2].health == 3
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (evade, peach, wine, slash)
    assert responder.asked == [(P1, AXE_REASON), (P1, AXE_CHOICE_REASON)]
    first_choice = responder.views[1]
    assert first_choice.kind == "subset"
    assert [option.label.startswith("手牌：") for option in first_choice.options] == [
        True,
        True,
    ]


def test_guan_shi_axe_decline_keeps_evade_and_cards() -> None:
    responder = AxeResponder(accept=False)
    runtime, rules, _recorder, ids = _runtime(
        {1: (SLASH, PEACH, WINE), 2: (EVADE,)}, responder=responder
    )
    state = runtime.state
    slash, peach, wine = ids[1]
    evade = ids[2][0]
    _equip_from_deck(state, P1, AXE)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.EVADED
    assert outcome.damage is None and outcome.forced_by is None
    assert outcome.discarded_cards == ()
    assert outcome.response is not None and outcome.response.logical.materials == (evade,)
    assert state.players[P2].health == 4
    assert state.hand(P1) == (peach, wine)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (evade, slash)
    assert responder.asked == [(P1, AXE_REASON)]


def test_guan_shi_axe_does_not_ask_with_fewer_than_two_own_cards() -> None:
    responder = AxeResponder(accept=True)
    runtime, rules, _recorder, ids = _runtime({1: (SLASH,), 2: (EVADE,)}, responder=responder)
    state = runtime.state
    slash = ids[1][0]
    _equip_from_deck(state, P1, AXE)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.EVADED
    assert outcome.damage is None and outcome.forced_by is None
    assert state.players[P2].health == 4
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) != ()
    assert responder.asked == []


def test_guan_shi_axe_cost_can_discard_silver_lion_and_recover_attacker() -> None:
    responder = AxeResponder(accept=True, choices=(1, 0))
    runtime, rules, _recorder, ids = _runtime({1: (SLASH, PEACH), 2: (EVADE,)}, responder=responder)
    state = runtime.state
    slash, peach = ids[1]
    _equip_from_deck(state, P1, AXE)
    lion = _equip_from_deck(state, P1, SILVER_LION)
    runtime.change_health(P1, -2, reason="test setup: wounded attacker")
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.forced_by == AXE
    assert outcome.discarded_cards == (lion, peach)
    assert outcome.recovery is not None
    assert (outcome.recovery.target, outcome.recovery.recovered) == (P1, 1)
    assert state.players[P1].health == 3
    assert state.hand(P1) == ()
    assert len(state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1))) == 1
    assert responder.views[1].kind == "subset"
    assert [option.label for option in responder.views[1].options] == [
        f"手牌：{describe(state.cards[peach])}",
        f"装备区：{describe(state.cards[lion])}",
    ]


def test_guan_shi_axe_forces_damage_after_red_bagua_virtual_evade() -> None:
    responder = AxeResponder(accept=True)
    runtime, rules, _recorder, ids = _runtime({1: (SLASH, PEACH, WINE), 2: ()}, responder=responder)
    state = runtime.state
    slash, peach, wine = ids[1]
    _equip_from_deck(state, P1, AXE)
    _equip_from_deck(state, P2, BAGUA)
    judgment = _force_top(state, red=True)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.damage is not None and outcome.damage.dealt == 1
    assert outcome.response is None and outcome.response_use is not None
    assert outcome.response_use.logical.name == "闪"
    assert outcome.response_use.logical.materials == ()
    assert outcome.response_use.logical.generated_by == BAGUA
    assert outcome.bagua is not None
    assert outcome.bagua.judgment_card == judgment and outcome.bagua.produced_evade
    assert outcome.forced_by == AXE
    assert outcome.discarded_cards == (peach, wine)
    assert state.players[P2].health == 3
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (judgment, peach, wine, slash)


def test_borrow_sword_forced_slash_uses_attacker_guan_shi_axe_after_evade() -> None:
    runtime, rules, _recorder, ids, responder = _borrow_runtime(
        {1: (BORROW_SWORD,), 2: (SLASH, PEACH, WINE), 3: (EVADE,)}
    )
    state = runtime.state
    borrow = ids[1][0]
    slash, peach, wine = ids[2]
    evade = ids[3][0]
    _borrow_equip(state, P2, AXE)
    responder.slash_script.append((P2, slash))
    responder.evade_script.append((P3, evade))
    responder.guan_shi_axe_answers.append(True)
    responder.guan_shi_axe_choice_indexes.extend((0, 1))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_borrow_sword(P1, borrow, P2, P3))

    assert outcome.status is TrickUseStatus.RESOLVED
    forced = outcome.slash
    assert forced is not None
    assert forced.evaded and forced.evade is not None
    assert forced.evade.logical.materials == (evade,)
    assert forced.damage is not None and forced.damage.dealt == 1
    assert forced.forced_by == AXE
    assert forced.discarded_cards == (peach, wine)
    assert state.players[P3].health == 3
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (evade, peach, wine, slash, borrow)
    assert (P2, AXE_REASON) in responder.asked
    assert responder.asked.count((P2, AXE_CHOICE_REASON)) == 1
