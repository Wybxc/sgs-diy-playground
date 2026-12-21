"""Candidate 八卦阵 optional judgment on the real target deck: nonformal prototype tests.

These tests exercise the shared domain judgment operation and public trace
recording. They do not promote the normalized historical entry to a frozen or
formally covered armor skill.
"""

from __future__ import annotations

import copy
from collections.abc import Callable
from dataclasses import replace

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import EventRecord, InvocationRecord
from sgs.engine.state import Card, ZoneKind, ZoneRef
from sgs.rules.domain import DamageNature, describe
from sgs.rules.domain.cards import is_red
from sgs.rules.standard_military import build_target_deck
from sgs.simulation import (
    PrototypeAction,
    PrototypeConfig,
    replay_prototype,
    run_prototype_game,
)
from sgs.simulation.standard_military_basic_run import ReplayMismatch
from sgs.simulation.standard_military_basic_use import (
    DUEL,
    EVADE,
    FIRE_SLASH,
    MARK_NAMESPACE,
    PEACH,
    PROTOTYPE_RULES_VERSION,
    SLASH,
    THUNDER_SLASH,
    WINE,
    BaguaJudgment,
    BasicUsePrototype,
    BasicUseResult,
)
from sgs.trace.serde import document_from_json, document_to_json
from tests.helpers import ScriptedPolicy, drive
from tests.test_standard_military_armor import _equipment, _give_armor
from tests.test_standard_military_basic_use import (
    P1,
    P2,
    P3,
    _decisions,
    _discard,
    _give,
    _named,
    _one,
    _processing,
    _table,
)

BAGUA_REASON = "standard_military.prototype/bagua"
EVADE_REASON = "standard_military.prototype/evade"
BAGUA_PROMPT = "是否发动【八卦阵】进行判定？若判定结果为红色，视为打出一张【闪】。"

Responder = Callable[[Observation, DecisionRequest, ChoiceView], Selection]


def _first_suit(deck: tuple[Card, ...], suit: str) -> Card:
    return next(card for card in deck if card.suit == suit)


def _reordered(deck: tuple[Card, ...], top: Card) -> tuple[Card, ...]:
    return (top, *(card for card in deck if card.id != top.id))


def _judgment_table(
    judgment: Card, responder: Responder | None = None, *, players: int = 3
) -> tuple[BasicUsePrototype, tuple[Card, ...]]:
    """Create a table whose real top card is ``judgment``.

    The full physical target deck is retained; only its deterministic order is
    changed so the shared judgment operation reveals the chosen real card.
    """

    deck = build_target_deck()
    return _table(responder, deck=_reordered(deck, judgment), players=players), deck


def _events_named(table: BasicUsePrototype, timing: str) -> list[EventRecord]:
    return [
        record
        for record in table.recorder.records
        if isinstance(record, EventRecord) and record.timing == timing
    ]


def _assert_bagua_confirmation(view: ChoiceView) -> None:
    assert view.kind == "options" and view.prompt == BAGUA_PROMPT
    assert [option.label for option in view.options] == ["发动八卦阵", "不发动"]
    assert all(option.action is None for option in view.options)


def _bagua_chooser(accept: bool) -> Responder:
    def answer(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        assert observation.observer == P2
        assert request.context.player == P2
        assert request.context.reason == BAGUA_REASON
        assert request.context.source_skill is None and request.context.invocation_id is None
        _assert_bagua_confirmation(view)
        return pick(view.options[0 if accept else 1].handle)

    return answer


@pytest.mark.parametrize(
    ("suit", "slash_face"),
    [("heart", SLASH), ("diamond", FIRE_SLASH), ("heart", THUNDER_SLASH)],
)
def test_red_bagua_judgment_is_a_virtual_evade_that_keeps_hand_and_armor(
    suit: str, slash_face: str
) -> None:
    deck = build_target_deck()
    judgment = _first_suit(deck, suit)
    assert is_red(judgment) and judgment.name != slash_face
    calls: list[tuple[PlayerId, str]] = []

    def accept(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        calls.append((observation.observer, request.context.reason))
        return _bagua_chooser(True)(observation, request, view)

    table, deck = _judgment_table(judgment, accept)
    bagua = _give_armor(table, deck, P2, "八卦阵", turn=1)
    held_evade = _one(deck, EVADE)
    slash = _one(deck, slash_face)
    _give(table, P2, held_evade)
    _give(table, P1, slash)
    assert table.state.cards_in(ZoneRef(ZoneKind.DECK))[0] == judgment.id
    table.enter_play(2, P1)

    result = drive(table.runtime, table.use_slash(P1, slash.id, P2))

    expected = BaguaJudgment(
        owner=P2,
        armor_card=bagua.id,
        judgment_card=judgment.id,
        name=judgment.name,
        suit=judgment.suit,
        rank=judgment.rank,
        red=True,
        produced_evade=True,
    )
    assert result == BasicUseResult("evaded", P1, slash.id, (P2,), bagua_judgment=expected)
    assert result.damage is None and result.response_card is None
    assert calls == [(P2, BAGUA_REASON)]
    assert table.state.players[P2].health == 4 and table.state.players[P2].alive
    assert table.state.hand(P2) == (held_evade.id,)
    assert _equipment(table, P2) == (int(bagua.id),)
    assert _discard(table) == (judgment.id, slash.id)
    assert _processing(table) == ()
    assert judgment.id not in table.state.cards_in(ZoneRef(ZoneKind.DECK))
    assert table.runtime.mark(P1, MARK_NAMESPACE, "slash_used_phase_2") == 1
    assert table.runtime.mark(P2, MARK_NAMESPACE, "slash_used_phase_2") == 0

    [decision] = _decisions(table)
    assert decision.player == P2 and decision.context == BAGUA_REASON and decision.accepted
    _assert_bagua_confirmation(decision.view)
    assert decision.selected == pick(decision.view.options[0].handle)
    assert (
        decision.source_skill is None
        and decision.invocation_id is None
        and decision.event_id is None
    )
    assert not any(isinstance(record, InvocationRecord) for record in table.recorder.records)
    [event] = _events_named(table, "judgment")
    assert event.actor == P2 and event.targets == (P2,) and event.source_card == judgment.id
    assert event.parent is None and event.source_skill is None
    assert event.payload == {
        "player": int(P2),
        "reason": "八卦阵",
        "card": int(judgment.id),
        "name": judgment.name,
        "suit": judgment.suit,
        "rank": judgment.rank,
        "heart": judgment.suit == "heart",
    }
    timings = [
        record.timing for record in table.recorder.records if isinstance(record, EventRecord)
    ]
    # The first event is the earlier equip move. Slash commitment is followed
    # by reveal, public judgment fact, judgment discard, then the virtual-evade
    # resolution that discards the physical Slash without touching the hand.
    assert timings == [
        "cards_moved",
        "cards_moved",
        "cards_moved",
        "judgment.before_result",
        "judgment",
        "cards_moved",
        "cards_moved",
    ]


@pytest.mark.parametrize("suit", ["spade", "club"])
def test_black_bagua_judgment_does_not_evade_and_empty_hand_takes_normal_damage(
    suit: str,
) -> None:
    deck = build_target_deck()
    judgment = _first_suit(deck, suit)
    assert not is_red(judgment) and judgment.name != SLASH
    calls: list[tuple[PlayerId, str]] = []

    def accept(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        calls.append((observation.observer, request.context.reason))
        return _bagua_chooser(True)(observation, request, view)

    table, deck = _judgment_table(judgment, accept)
    bagua = _give_armor(table, deck, P2, "八卦阵", turn=1)
    slash = _one(deck, SLASH)
    _give(table, P1, slash)
    assert table.state.hand(P2) == ()
    table.enter_play(2, P1)

    result = drive(table.runtime, table.use_slash(P1, slash.id, P2))

    expected = BaguaJudgment(
        owner=P2,
        armor_card=bagua.id,
        judgment_card=judgment.id,
        name=judgment.name,
        suit=judgment.suit,
        rank=judgment.rank,
        red=False,
        produced_evade=False,
    )
    assert isinstance(result, BasicUseResult) and result.status == "damaged"
    assert (result.user, result.card, result.targets) == (P1, slash.id, (P2,))
    assert result.bagua_judgment == expected and result.response_card is None
    assert result.damage is not None
    assert (result.damage.requested, result.damage.dealt) == (1, 1)
    assert result.damage.nature is DamageNature.NORMAL and not result.damage.prevented
    assert (result.damage.hp_before, result.damage.hp_after_resolution) == (4, 3)
    assert table.state.players[P2].health == 3 and table.state.players[P2].alive
    assert table.state.hand(P2) == () and _equipment(table, P2) == (int(bagua.id),)
    assert _discard(table) == (judgment.id, slash.id) and _processing(table) == ()
    assert calls == [(P2, BAGUA_REASON)]
    [decision] = _decisions(table)
    assert decision.player == P2 and decision.context == BAGUA_REASON and decision.accepted
    _assert_bagua_confirmation(decision.view)
    assert decision.selected == pick(decision.view.options[0].handle)
    [event] = _events_named(table, "judgment")
    assert event.payload["suit"] == suit and event.payload["heart"] is False
    assert event.payload["card"] == int(judgment.id)


def test_declining_bagua_performs_no_judgment_and_still_allows_declining_physical_evade() -> None:
    deck = build_target_deck()
    judgment = _first_suit(deck, "heart")
    reasons: list[str] = []
    evade, slash = _one(deck, EVADE), _one(deck, SLASH)

    def decline_both(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert observation.observer == P2
        reasons.append(request.context.reason)
        if request.context.reason == BAGUA_REASON:
            _assert_bagua_confirmation(view)
            return pick(view.options[1].handle)
        assert request.context.reason == EVADE_REASON
        assert view.kind == "optional" and view.prompt == "是否打出一张「闪」抵消此【杀】？"
        assert [option.label for option in view.children[0].options] == [f"打出{describe(evade)}"]
        return Selection("none")

    table, deck = _judgment_table(judgment, decline_both)
    bagua = _give_armor(table, deck, P2, "八卦阵", turn=1)
    _give(table, P2, evade)
    _give(table, P1, slash)
    table.enter_play(2, P1)

    result = drive(table.runtime, table.use_slash(P1, slash.id, P2))

    assert isinstance(result, BasicUseResult) and result.status == "damaged"
    assert (result.user, result.card, result.targets) == (P1, slash.id, (P2,))
    assert result.bagua_judgment is None and result.response_card is None
    assert result.damage is not None and (result.damage.requested, result.damage.dealt) == (1, 1)
    assert table.state.players[P2].health == 3 and table.state.players[P2].alive
    assert table.state.hand(P2) == (evade.id,) and _equipment(table, P2) == (int(bagua.id),)
    assert table.state.cards_in(ZoneRef(ZoneKind.DECK))[0] == judgment.id
    assert _discard(table) == (slash.id,) and _processing(table) == ()
    assert reasons == [BAGUA_REASON, EVADE_REASON]
    assert _events_named(table, "judgment") == []
    first, second = _decisions(table)
    assert first.context == BAGUA_REASON and first.accepted
    _assert_bagua_confirmation(first.view)
    assert first.selected == pick(first.view.options[1].handle)
    assert second.context == EVADE_REASON and second.accepted
    assert second.view.kind == "optional" and second.selected == Selection("none")


def test_black_judgment_can_be_followed_by_physical_evade_from_hand_and_keeps_other_card() -> None:
    deck = build_target_deck()
    judgment = _first_suit(deck, "club")
    evades = _named(deck, EVADE)
    first_evade, second_evade = evades[0], evades[1]
    slash = _one(deck, SLASH)
    reasons: list[str] = []

    def accept_then_play_second(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert observation.observer == P2
        reasons.append(request.context.reason)
        if request.context.reason == BAGUA_REASON:
            _assert_bagua_confirmation(view)
            return pick(view.options[0].handle)
        assert request.context.reason == EVADE_REASON
        assert view.kind == "optional"
        options = view.children[0].options
        assert [option.label for option in options] == [
            f"打出{describe(first_evade)}",
            f"打出{describe(second_evade)}",
        ]
        return Selection("some", items=(pick(options[1].handle),))

    table, deck = _judgment_table(judgment, accept_then_play_second)
    bagua = _give_armor(table, deck, P2, "八卦阵", turn=1)
    _give(table, P2, first_evade, second_evade)
    _give(table, P1, slash)
    table.enter_play(2, P1)

    result = drive(table.runtime, table.use_slash(P1, slash.id, P2))

    expected = BaguaJudgment(
        owner=P2,
        armor_card=bagua.id,
        judgment_card=judgment.id,
        name=judgment.name,
        suit=judgment.suit,
        rank=judgment.rank,
        red=False,
        produced_evade=False,
    )
    assert result == BasicUseResult(
        "evaded",
        P1,
        slash.id,
        (P2,),
        response_card=second_evade.id,
        bagua_judgment=expected,
    )
    assert result.damage is None
    assert table.state.players[P2].health == 4 and table.state.players[P2].alive
    assert table.state.hand(P2) == (first_evade.id,)
    assert _equipment(table, P2) == (int(bagua.id),)
    assert _discard(table) == (judgment.id, second_evade.id, slash.id)
    assert _processing(table) == ()
    assert reasons == [BAGUA_REASON, EVADE_REASON]
    first, second = _decisions(table)
    assert (first.context, second.context) == (BAGUA_REASON, EVADE_REASON)
    assert first.accepted and second.accepted
    assert _events_named(table, "damage.before") == []
    assert len(_events_named(table, "judgment")) == 1


def test_only_target_owned_bagua_is_consulted_never_another_seats_armor() -> None:
    deck = build_target_deck()
    table, deck = _judgment_table(_first_suit(deck, "heart"))
    bagua = _give_armor(table, deck, P3, "八卦阵", turn=1)
    slash = _one(deck, SLASH)
    _give(table, P1, slash)
    table.enter_play(2, P1)

    result = drive(table.runtime, table.use_slash(P1, slash.id, P2))

    assert isinstance(result, BasicUseResult) and result.status == "damaged"
    assert result.bagua_judgment is None and result.response_card is None
    assert result.damage is not None and (result.damage.requested, result.damage.dealt) == (1, 1)
    assert table.state.players[P2].health == 3 and table.state.players[P3].health == 4
    assert _equipment(table, P3) == (int(bagua.id),) and _equipment(table, P2) == ()
    assert table.state.cards_in(ZoneRef(ZoneKind.DECK))[0] != bagua.id
    assert _discard(table) == (slash.id,) and _decisions(table) == []
    assert _events_named(table, "judgment") == []


def test_bagua_does_not_trigger_when_duel_never_needs_a_dodge() -> None:
    deck = build_target_deck()
    judgment = _first_suit(deck, "heart")
    table, deck = _judgment_table(judgment)
    bagua = _give_armor(table, deck, P2, "八卦阵", turn=1)
    duel, evade = _one(deck, DUEL), _one(deck, EVADE)
    _give(table, P2, evade)
    _give(table, P1, duel)
    table.enter_play(2, P1)

    result = drive(table.runtime, table.use_duel(P1, duel.id, P2))

    assert isinstance(result, BasicUseResult) and result.status == "damaged"
    assert result.bagua_judgment is None and result.response_card is None
    assert result.damage is not None and (result.damage.requested, result.damage.dealt) == (1, 1)
    assert result.damage.nature is DamageNature.NORMAL
    assert table.state.players[P2].health == 3 and table.state.players[P2].alive
    assert table.state.hand(P2) == (evade.id,) and _equipment(table, P2) == (int(bagua.id),)
    assert table.state.cards_in(ZoneRef(ZoneKind.DECK))[0] == judgment.id
    assert _discard(table) == (duel.id,) and _decisions(table) == []
    assert _events_named(table, "judgment") == []


def test_black_bagua_judgment_damage_still_receives_candidate_wine_and_guding_bonus() -> None:
    deck = build_target_deck()
    judgment = _first_suit(deck, "spade")
    table, deck = _judgment_table(judgment, _bagua_chooser(True))
    bagua = _give_armor(table, deck, P2, "八卦阵", turn=1)
    guding, wine, slash = _one(deck, "古锭刀"), _one(deck, WINE), _one(deck, SLASH)
    _give(table, P1, guding, wine, slash)
    table.enter_play(2, P1)
    assert drive(table.runtime, table.use_equip(P1, guding.id)).status == "equipped"
    assert drive(table.runtime, table.use_wine(P1, wine.id)).status == "wine_armed"
    assert table.state.hand(P2) == ()

    result = drive(table.runtime, table.use_slash(P1, slash.id, P2))

    assert isinstance(result, BasicUseResult) and result.status == "damaged"
    assert result.damage is not None
    assert (result.damage.requested, result.damage.dealt) == (3, 3)
    assert result.damage.nature is DamageNature.NORMAL and not result.damage.prevented
    assert (result.damage.hp_before, result.damage.hp_after_resolution) == (4, 1)
    assert result.damage.dying is None
    assert result.bagua_judgment is not None and not result.bagua_judgment.produced_evade
    assert result.response_card is None
    assert table.state.players[P2].alive and table.state.players[P2].health == 1
    assert _equipment(table, P1) == (int(guding.id),) and _equipment(table, P2) == (int(bagua.id),)
    assert _discard(table) == (wine.id, judgment.id, slash.id) and _processing(table) == ()
    assert table.runtime.mark(P1, MARK_NAMESPACE, "wine_pending_turn_plus_one") == 0
    assert table.runtime.mark(P1, MARK_NAMESPACE, "slash_used_phase_2") == 1
    assert len(_decisions(table)) == 1


def test_red_bagua_virtual_evade_still_consumes_wine_committed_to_the_slash() -> None:
    deck = build_target_deck()
    judgment = _first_suit(deck, "heart")
    table, deck = _judgment_table(judgment, _bagua_chooser(True))
    _give_armor(table, deck, P2, "八卦阵", turn=1)
    wine, slash = _one(deck, WINE), _one(deck, SLASH)
    _give(table, P1, wine, slash)
    table.enter_play(2, P1)
    assert drive(table.runtime, table.use_wine(P1, wine.id)).status == "wine_armed"
    assert table.runtime.mark(P1, MARK_NAMESPACE, "wine_pending_turn_plus_one") == 3

    result = drive(table.runtime, table.use_slash(P1, slash.id, P2))

    assert result.status == "evaded" and result.response_card is None and result.damage is None
    assert result.bagua_judgment is not None and result.bagua_judgment.produced_evade
    assert table.state.players[P2].health == 4 and table.state.players[P2].alive
    assert table.runtime.mark(P1, MARK_NAMESPACE, "wine_pending_turn_plus_one") == 0
    assert table.runtime.mark(P1, MARK_NAMESPACE, "slash_used_phase_2") == 1
    assert _discard(table) == (wine.id, judgment.id, slash.id)
    assert _processing(table) == () and _events_named(table, "damage.before") == []


def test_bagua_judgment_uses_shared_discard_recycle_when_deck_is_empty() -> None:
    deck = build_target_deck()
    judgment = _first_suit(deck, "heart")
    table = _table(_bagua_chooser(True))
    bagua = _give_armor(table, deck, P2, "八卦阵", turn=1)
    slash = _one(deck, SLASH)
    _give(table, P1, slash)
    table.state.move_cards((judgment.id,), ZoneRef(ZoneKind.DISCARD))
    table.state.move_cards(table.state.cards_in(ZoneRef(ZoneKind.DECK)), ZoneRef(ZoneKind.HAND, P3))
    assert table.state.cards_in(ZoneRef(ZoneKind.DECK)) == ()
    assert _discard(table) == (judgment.id,)
    table.enter_play(2, P1)

    result = drive(table.runtime, table.use_slash(P1, slash.id, P2))

    assert result.status == "evaded" and result.damage is None and result.response_card is None
    assert result.bagua_judgment == BaguaJudgment(
        owner=P2,
        armor_card=bagua.id,
        judgment_card=judgment.id,
        name=judgment.name,
        suit=judgment.suit,
        rank=judgment.rank,
        red=True,
        produced_evade=True,
    )
    assert table.state.cards_in(ZoneRef(ZoneKind.DECK)) == ()
    assert _discard(table) == (judgment.id, slash.id)
    assert table.state.players[P2].health == 4 and _equipment(table, P2) == (int(bagua.id),)
    assert len(_events_named(table, "judgment")) == 1 and len(_decisions(table)) == 1


def test_bagua_judgment_is_not_offered_when_no_judgment_card_can_be_supplied() -> None:
    deck = build_target_deck()
    bagua, slash = _one(deck, "八卦阵"), _one(deck, SLASH)
    table = _table()  # Any unexpected confirmation fails the default policy.
    _give(table, P2, bagua)
    _give(table, P1, slash)
    table.enter_play(1, P2)
    assert drive(table.runtime, table.use_equip(P2, bagua.id)).status == "equipped"
    remaining = table.state.cards_in(ZoneRef(ZoneKind.DECK))
    table.state.move_cards(remaining, ZoneRef(ZoneKind.HAND, P3))
    assert table.state.cards_in(ZoneRef(ZoneKind.DECK)) == ()
    assert table.state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    table.enter_play(2, P1)

    result = drive(table.runtime, table.use_slash(P1, slash.id, P2))

    assert isinstance(result, BasicUseResult) and result.status == "damaged"
    assert result.bagua_judgment is None and result.response_card is None
    assert result.damage is not None and (result.damage.requested, result.damage.dealt) == (1, 1)
    assert table.state.players[P2].health == 3 and table.state.players[P2].alive
    assert _equipment(table, P2) == (int(bagua.id),)
    assert _discard(table) == (slash.id,) and _decisions(table) == []
    assert _events_named(table, "judgment") == []


def test_runner_records_and_replays_bagua_judgment_virtual_evade_without_spending_hand() -> None:
    deck = build_target_deck()
    inert_for_p1 = _one(deck, DUEL)
    bagua = _one(deck, "八卦阵")
    slash = _one(deck, SLASH)
    p2_evade = _one(deck, EVADE)
    harmless_for_p1 = _one(deck, WINE)
    p2_peach = _one(deck, PEACH)
    judgment = next(card for card in deck if card.name == "桃园结义" and card.suit == "heart")
    leading = (
        inert_for_p1,
        bagua,
        slash,
        p2_evade,
        harmless_for_p1,
        p2_peach,
        judgment,
    )
    leading_ids = {card.id for card in leading}
    assert len(leading_ids) == 7 and is_red(judgment)
    ordered = (*leading, *(card for card in deck if card.id not in leading_ids))
    calls: list[tuple[PlayerId, str]] = []

    def accept(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        calls.append((observation.observer, request.context.reason))
        assert observation.observer == P2 and request.context.reason == BAGUA_REASON
        _assert_bagua_confirmation(view)
        return pick(view.options[0].handle)

    policy = ScriptedPolicy(accept)
    actions = (
        PrototypeAction("enter_play", player=P2, turn=1),
        PrototypeAction("use_equip", player=P2, card=bagua.id),
        PrototypeAction("enter_play", player=P1, turn=2),
        PrototypeAction("use_slash", player=P1, card=slash.id, target=P2),
    )
    config = PrototypeConfig(
        seed=41,
        game_id="prototype-replay-candidate-bagua",
        players=2,
        deal=3,
        deck=ordered,
        actions=actions,
    )
    original = run_prototype_game(config, {P1: policy, P2: policy})

    [event_result, slash_result] = original.results
    assert event_result == BasicUseResult("equipped", P2, bagua.id, (P2,))
    assert slash_result.status == "evaded" and slash_result.response_card is None
    assert slash_result.damage is None
    assert slash_result.bagua_judgment == BaguaJudgment(
        owner=P2,
        armor_card=bagua.id,
        judgment_card=judgment.id,
        name=judgment.name,
        suit="heart",
        rank=judgment.rank,
        red=True,
        produced_evade=True,
    )
    assert calls == [(P2, BAGUA_REASON)]
    assert original.document.rules_version == PROTOTYPE_RULES_VERSION
    assert original.document.rules_version == "standard_military.basic-use.prototype.v9"
    assert original.document.final_state is not None
    assert original.document.final_state["zones"]["equipment:2"] == [int(bagua.id)]
    assert original.document.final_state["zones"]["discard:"] == [int(judgment.id), int(slash.id)]
    assert original.table.state.players[P2].health == 4
    assert original.table.state.hand(P2) == (p2_evade.id, p2_peach.id)
    assert original.document.outcome is not None
    raw = original.document.outcome["results"][1]
    assert raw["status"] == "evaded" and raw["response_card"] is None and raw["damage"] is None
    assert raw["bagua_judgment"] == {
        "owner": int(P2),
        "armor_card": int(bagua.id),
        "judgment_card": int(judgment.id),
        "name": judgment.name,
        "suit": judgment.suit,
        "rank": judgment.rank,
        "red": True,
        "produced_evade": True,
    }
    assert any(
        isinstance(record, EventRecord)
        and record.timing == "judgment"
        and record.source_card == judgment.id
        for record in original.document.records
    )

    restored = document_from_json(document_to_json(original.document))
    replayed = replay_prototype(restored)
    assert replayed.results == original.results
    assert replayed.table.state.snapshot() == original.document.final_state
    assert _equipment(replayed.table, P2) == (int(bagua.id),)
    assert _discard(replayed.table) == (judgment.id, slash.id)
    assert _decisions(replayed.table) and len(_decisions(replayed.table)) == 1
    tampered_outcome = copy.deepcopy(original.document.outcome)
    assert tampered_outcome is not None
    tampered_outcome["results"][1]["bagua_judgment"]["produced_evade"] = False
    with pytest.raises(ReplayMismatch, match="outcome"):
        replay_prototype(replace(restored, outcome=tampered_outcome))
