"""Executable, non-admitted basic-use settlement slice on the target deck.

These are engine behavior and boundary tests, not formal effect coverage.
The prototype deliberately rejects unsupported interactions instead of using
fixture general skills or simplified official substitutes.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, cast

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation, VisibleCard
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord
from sgs.engine.errors import DecisionRejectedError
from sgs.engine.state import Card, SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import DamageNature, DamageOutcome, RecoveryOutcome, describe
from sgs.rules.standard_military import build_target_deck
from sgs.simulation.standard_military_basic_use import (
    EVADE,
    INSIGHT,
    NULLIFY,
    PEACH,
    PROTOTYPE_RULES_VERSION,
    SLASH,
    BasicUsePrototype,
    BasicUseResult,
    UseRejected,
    alive_distance,
)
from tests.helpers import ScriptedPolicy, drive

P1, P2, P3, P4 = PlayerId(1), PlayerId(2), PlayerId(3), PlayerId(4)
Responder = Callable[[Observation, DecisionRequest, ChoiceView], Selection]


def _named(deck: tuple[Card, ...], name: str) -> tuple[Card, ...]:
    return tuple(card for card in deck if card.name == name)


def _one(deck: tuple[Card, ...], name: str, index: int = 0) -> Card:
    return _named(deck, name)[index]


def _table(
    responder: Responder | None = None,
    *,
    players: int = 3,
    deck: tuple[Card, ...] | None = None,
) -> BasicUsePrototype:
    def unexpected(*_args: Any) -> Selection:
        raise AssertionError("policy was not expected to be asked")

    policy = ScriptedPolicy(unexpected if responder is None else responder)
    return BasicUsePrototype(
        {PlayerId(index + 1): policy for index in range(players)},
        players=players,
        deck=deck,
        deal=0,
    )


def _give(table: BasicUsePrototype, player: PlayerId, *cards: Card) -> None:
    table.state.move_cards(tuple(card.id for card in cards), ZoneRef(ZoneKind.HAND, player))


def _discard(table: BasicUsePrototype) -> tuple[CardId, ...]:
    return table.state.cards_in(ZoneRef(ZoneKind.DISCARD))


def _processing(table: BasicUsePrototype) -> tuple[CardId, ...]:
    return table.state.cards_in(ZoneRef(ZoneKind.PROCESSING))


def _timings(table: BasicUsePrototype) -> list[str]:
    return [record.timing for record in table.recorder.records if isinstance(record, EventRecord)]


def _decisions(table: BasicUsePrototype) -> list[DecisionRecord]:
    return [record for record in table.recorder.records if isinstance(record, DecisionRecord)]


def test_constructor_validates_deal_and_requires_every_seat_policy() -> None:
    policy = ScriptedPolicy(lambda *_args: Selection("none"))
    for bad_deal in (-1, 5, True, 1.5):
        with pytest.raises(ValueError, match="deal count"):
            BasicUsePrototype({P1: policy, P2: policy}, players=2, deal=cast(Any, bad_deal))
    for bad_players in (0, 1, True):
        with pytest.raises(ValueError, match="at least two players"):
            BasicUsePrototype({P1: policy, P2: policy}, players=cast(Any, bad_players))
    with pytest.raises(ValueError, match="policy for every seat; missing \\(2,\\)"):
        BasicUsePrototype({P1: policy}, players=2)


def test_alive_distance_is_the_prototype_base_ring_and_skips_dead_seats() -> None:
    table = _table(players=4)
    assert (
        len(table.state.cards) == 161 and len(table.state.cards_in(ZoneRef(ZoneKind.DECK))) == 161
    )
    assert alive_distance(table.state, P1, P1) == 0
    for source, target, expected in (
        (P1, P2, 1),
        (P2, P1, 1),
        (P1, P3, 2),
        (P1, P4, 1),
        (P2, P4, 2),
    ):
        assert alive_distance(table.state, source, target) == expected
    # A dead seat is skipped in both directions; this is base distance only.
    table.state.players[P2].alive = False
    assert alive_distance(table.state, P1, P3) == 1
    assert alive_distance(table.state, P3, P1) == 1
    assert alive_distance(table.state, P3, P4) == 1
    with pytest.raises(UseRejected, match="dead player"):
        alive_distance(table.state, P1, P2)
    with pytest.raises(UseRejected, match="dead player"):
        alive_distance(table.state, P2, P1)
    with pytest.raises(UseRejected, match="unknown player"):
        alive_distance(table.state, P1, PlayerId(99))
    # The only remaining living player has base distance zero to themselves.
    table.state.players[P3].alive = False
    table.state.players[P4].alive = False
    assert alive_distance(table.state, P1, P1) == 0


def test_slash_without_evade_resolves_on_actual_target_cards_and_trace() -> None:
    table = _table()
    physical = _one(build_target_deck(), SLASH)
    assert physical.name == SLASH
    _give(table, P1, physical)
    other = _one(build_target_deck(), PEACH)
    _give(table, P2, other)
    table.enter_play(1, P1)

    result = drive(table.runtime, table.use_slash(P1, physical.id, P2))

    assert isinstance(result, BasicUseResult) and result.status == "damaged"
    assert (result.user, result.card, result.targets) == (P1, physical.id, (P2,))
    assert result.damage == DamageOutcome(
        requested=1,
        dealt=1,
        prevented=False,
        nature=DamageNature.NORMAL,
        hp_before=4,
        hp_after_application=3,
        hp_after_resolution=3,
        alive_after_resolution=True,
    )
    assert result.response_card is None and result.recovery is None and result.drawn == ()
    assert table.state.players[P2].health == 3 and table.state.players[P1].health == 4
    assert physical.id not in table.state.hand(P1) and _processing(table) == ()
    assert table.state.hand(P2) == (other.id,) and _discard(table) == (physical.id,)
    assert table.runtime.rules_version == PROTOTYPE_RULES_VERSION
    assert table.rules.skills == {} and table.state.players[P1].skills == []
    assert _timings(table) == ["cards_moved", "damage.after", "damage.before", "cards_moved"]
    assert _decisions(table) == []
    assert not any(isinstance(record, InvocationRecord) for record in table.recorder.records)


def test_evade_uses_own_opaque_options_moves_the_chosen_card_and_cancels_damage() -> None:
    deck = build_target_deck()
    evades = _named(deck, EVADE)
    first, second = evades[0], evades[1]
    secret = _one(deck, NULLIFY)
    slashes = _named(deck, SLASH)
    slash, other_slash, hidden_slash = slashes[0], slashes[1], slashes[2]
    seen: list[tuple[Observation, DecisionRequest, ChoiceView, Selection]] = []

    def answer(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        assert view.kind == "optional" and len(view.children) == 1
        inner = view.children[0]
        assert inner.kind == "options" and inner.prompt == "请选择要打出的「闪」"
        assert [option.label for option in inner.options] == [
            f"打出{describe(first)}",
            f"打出{describe(second)}",
        ]
        selected = Selection("some", items=(pick(inner.options[1].handle),))
        seen.append((observation, request, view, selected))
        return selected

    table = _table(answer)
    _give(table, P1, slash, other_slash)
    _give(table, P2, first, second)
    _give(table, P3, secret, hidden_slash)
    table.enter_play(1, P1)

    result = drive(table.runtime, table.use_slash(P1, slash.id, P2))

    assert result == BasicUseResult("evaded", P1, slash.id, (P2,), response_card=second.id)
    assert result.damage is None and result.recovery is None and result.drawn == ()
    assert table.state.players[P2].health == 4
    assert table.state.hand(P2) == (first.id,)
    assert _discard(table) == (second.id, slash.id) and _processing(table) == ()
    assert table.state.hand(P1) == (other_slash.id,)
    assert table.state.hand(P3) == (secret.id, hidden_slash.id)
    assert "damage.before" not in _timings(table) and "damage.after" not in _timings(table)
    assert _timings(table) == ["cards_moved", "cards_moved", "cards_moved"]
    assert not any(isinstance(record, InvocationRecord) for record in table.recorder.records)

    [(observation, request, view, selected)] = seen
    assert (
        request.context.player == P2
        and request.context.reason == "standard_military.prototype/evade"
    )
    assert (request.context.turn, request.context.phase) == (1, "play")
    assert request.context.source_skill is None and request.context.invocation_id is None
    assert request.context.event_id is None
    assert observation.observer == P2 and observation.active_player == P1
    assert (observation.turn, observation.phase) == (1, "play")
    assert observation.alive == (P1, P2, P3)
    own = next(player for player in observation.players if player.id == P2)
    assert own.hand == tuple(
        VisibleCard(card.id, card.name, card.suit, card.rank) for card in (first, second)
    )
    for player in observation.players:
        if player.id != P2:
            assert player.hand is None
            assert player.hand_count > 0
    assert observation.processing == (VisibleCard(slash.id, slash.name, slash.suit, slash.rank),)
    handles = [option.handle for option in view.children[0].options]
    assert all(handle.startswith("d1:") for handle in handles)
    assert handles == [
        handle for handle in handles if handle not in {str(first.id), str(second.id)}
    ]
    records = _decisions(table)
    assert len(records) == 1
    decision = records[0]
    assert (decision.player, decision.context, decision.accepted) == (
        P2,
        request.context.reason,
        True,
    )
    assert decision.view == view and decision.selected == selected
    assert (
        decision.source_skill is None
        and decision.invocation_id is None
        and decision.event_id is None
    )


def test_target_may_decline_evade_and_keeps_its_card() -> None:
    deck = build_target_deck()
    slash = _named(deck, SLASH)[0]
    evade = _named(deck, EVADE)[0]
    asked: list[tuple[PlayerId, str]] = []

    def decline(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        assert view.kind == "optional" and [
            option.label for option in view.children[0].options
        ] == [f"打出{describe(evade)}"]
        asked.append((observation.observer, request.context.reason))
        return Selection("none")

    table = _table(decline)
    _give(table, P1, slash)
    _give(table, P2, evade)
    table.enter_play(1, P1)

    result = drive(table.runtime, table.use_slash(P1, slash.id, P2))

    assert result.status == "damaged" and result.damage is not None
    assert result.damage.dealt == 1 and result.response_card is None
    assert asked == [(P2, "standard_military.prototype/evade")]
    assert table.state.players[P2].health == 3 and table.state.hand(P2) == (evade.id,)
    assert _discard(table) == (slash.id,)
    [(decision)] = _decisions(table)
    assert decision.accepted and decision.selected == Selection("none")
    assert "damage.before" in _timings(table) and "damage.after" in _timings(table)


def test_rejected_evade_selection_never_fabricates_a_response_or_damage() -> None:
    deck = build_target_deck()
    slash = _named(deck, SLASH)[0]
    evade = _named(deck, EVADE)[0]
    table = _table(
        lambda *_args: Selection("some", items=(Selection("option", handle="d1:forged"),))
    )
    _give(table, P1, slash)
    _give(table, P2, evade)
    table.enter_play(1, P1)

    with pytest.raises(DecisionRejectedError):
        drive(table.runtime, table.use_slash(P1, slash.id, P2))

    assert table.state.players[P2].health == 4
    assert table.state.hand(P2) == (evade.id,) and table.state.hand(P1) == ()
    assert _processing(table) == (slash.id,) and evade.id not in _discard(table)
    [(decision)] = _decisions(table)
    assert not decision.accepted and decision.rejection_reason and decision.selected is not None
    assert "damage.before" not in _timings(table) and "damage.after" not in _timings(table)
    # Commitment is not rolled back after the response fails. Fail closed rather
    # than treating the still-committed Slash as available in hand.
    records_before_followup = len(table.recorder.records)
    with pytest.raises(UseRejected, match="no workflow for cards left in processing"):
        drive(table.runtime, table.use_slash(P1, slash.id, P2))
    assert len(table.recorder.records) == records_before_followup


def test_slash_use_accounting_is_per_entered_phase_and_player_not_per_card() -> None:
    deck = build_target_deck()
    slashes = _named(deck, SLASH)
    first, second, third = slashes[0], slashes[1], slashes[2]
    table = _table()
    _give(table, P1, first, second)
    _give(table, P2, third)
    table.enter_play(1, P1)

    assert drive(table.runtime, table.use_slash(P1, first.id, P2)).status == "damaged"
    snapshot = table.state.snapshot()
    record_count = len(table.recorder.records)
    with pytest.raises(UseRejected, match="one Slash use per entered play phase"):
        drive(table.runtime, table.use_slash(P1, second.id, P2))
    assert table.state.snapshot() == snapshot and len(table.recorder.records) == record_count
    assert table.state.hand(P1) == (second.id,) and _processing(table) == ()
    assert table.state.players[P2].health == 3

    # A different player has independent usage in their own phase.
    table.enter_play(2, P2)
    assert table.state.players[P2].health == 3
    assert drive(table.runtime, table.use_slash(P2, third.id, P1)).status == "damaged"
    assert table.state.players[P1].health == 3 and table.state.players[P2].health == 3

    # A fresh play-phase instance for P1 in a later turn may use its retained Slash.
    table.enter_play(3, P1)
    result = drive(table.runtime, table.use_slash(P1, second.id, P2))
    assert result.status == "damaged" and result.damage is not None
    assert table.state.players[P2].health == 2 and table.state.players[P1].health == 3
    assert _discard(table) == (first.id, third.id, second.id)


def _assert_rejected_without_change(table: BasicUsePrototype, request: Any, pattern: str) -> None:
    before = table.state.snapshot()
    count = len(table.recorder.records)
    with pytest.raises(UseRejected, match=pattern):
        drive(table.runtime, request)
    assert table.state.snapshot() == before and len(table.recorder.records) == count


def test_slash_legality_rejects_wrong_phase_ownership_card_type_range_and_lethal() -> None:
    deck = build_target_deck()
    slashes = _named(deck, SLASH)
    slash, other = slashes[0], slashes[1]
    fire, thunder = _one(deck, "火杀"), _one(deck, "雷杀")
    evade = _named(deck, EVADE)[0]
    # Four seats are needed for a target at distance two from P1.
    table = _table(players=4)
    _give(table, P1, slash, fire, thunder, evade)
    _give(table, P2, other)

    _assert_rejected_without_change(
        table, table.use_slash(P1, slash.id, P2), "require the user's own entered play phase"
    )
    table.enter_play(1, P1)
    _assert_rejected_without_change(
        table, table.use_slash(P2, other.id, P1), "require the user's own entered play phase"
    )
    _assert_rejected_without_change(
        table, table.use_slash(P1, other.id, P2), "not in the user's hand"
    )
    _assert_rejected_without_change(
        table, table.use_slash(P1, CardId(999), P2), "not in the user's hand"
    )
    for wrong_face in (fire, thunder, evade):
        _assert_rejected_without_change(
            table, table.use_slash(P1, wrong_face.id, P2), "requires a physical 杀"
        )
    _assert_rejected_without_change(
        table, table.use_slash(P1, slash.id, P1), "another living player"
    )
    _assert_rejected_without_change(
        table, table.use_slash(P1, slash.id, PlayerId(99)), "another living"
    )
    _assert_rejected_without_change(table, table.use_slash(P1, slash.id, P3), "base attack range 1")
    assert table.state.hand(P1) == (slash.id, fire.id, thunder.id, evade.id)
    assert _decisions(table) == [] and _processing(table) == ()

    table.runtime.change_health(P2, -3, reason="test setup: target at one health")
    assert table.state.players[P2].health == 1
    _assert_rejected_without_change(
        table, table.use_slash(P1, slash.id, P2), "lethal Slash requires formal dying windows"
    )
    assert (
        table.runtime.mark(P1, "standard_military.basic_use.prototype", "slash_used_phase_1") == 0
    )
    assert table.state.hand(P2) == (other.id,)
    assert _decisions(table) == [] and _timings(table) == []


def test_unsupported_table_interactions_fail_closed_without_mutation() -> None:
    deck = build_target_deck()
    slash = _named(deck, SLASH)[0]
    peach = _named(deck, PEACH)[0]
    insight = _named(deck, INSIGHT)[0]
    weapon = _one(deck, "诸葛连弩")
    table = _table()
    _give(table, P1, slash, peach, insight)
    table.enter_play(1, P1)
    table.state.move_cards((weapon.id,), ZoneRef(ZoneKind.EQUIPMENT, P3))
    _assert_rejected_without_change(
        table, table.use_slash(P1, slash.id, P2), "equipment effects are outside"
    )
    _assert_rejected_without_change(
        table, table.use_peach(P1, peach.id), "equipment effects are outside"
    )
    _assert_rejected_without_change(
        table, table.use_insight(P1, insight.id), "equipment effects are outside"
    )
    table.state.move_cards((weapon.id,), ZoneRef(ZoneKind.DECK))
    table.state.move_cards((weapon.id,), ZoneRef(ZoneKind.JUDGE, P3))
    _assert_rejected_without_change(table, table.use_slash(P1, slash.id, P2), "judgment-area cards")
    table.state.move_cards((weapon.id,), ZoneRef(ZoneKind.DECK))
    table.state.players[P2].skills.append(SkillGrant(1, SkillId("test.prototype.unsupported")))
    _assert_rejected_without_change(table, table.use_slash(P1, slash.id, P2), "skills are outside")
    _assert_rejected_without_change(table, table.use_peach(P1, peach.id), "skills are outside")


def test_peach_recovers_one_per_use_up_to_maximum_and_rejects_unwounded_or_dying() -> None:
    deck = build_target_deck()
    peaches = _named(deck, PEACH)
    first, second, third = peaches[0], peaches[1], peaches[2]
    table = _table()
    _give(table, P1, first, second, third)
    _give(table, P2, peach := peaches[3])
    table.enter_play(1, P1)

    _assert_rejected_without_change(table, table.use_peach(P1, first.id), "wounded user")
    _assert_rejected_without_change(table, table.use_peach(P2, peach.id), "own entered play phase")
    table.runtime.change_health(P1, -2, reason="test setup: wounded")
    result = drive(table.runtime, table.use_peach(P1, first.id))
    assert isinstance(result, BasicUseResult) and result.status == "healed"
    assert result.recovery == RecoveryOutcome(P1, 1, 2, 3, 1)
    assert result.damage is None and result.response_card is None and result.drawn == ()
    assert (result.user, result.card, result.targets) == (P1, first.id, (P1,))
    assert table.state.players[P1].health == 3 and table.state.hand(P1) == (second.id, third.id)
    assert _discard(table) == (first.id,)
    assert table.state.hand(P2) == (peach.id,) and table.state.players[P2].health == 4
    assert _timings(table) == ["cards_moved", "healed"] and _decisions(table) == []

    second_result = drive(table.runtime, table.use_peach(P1, second.id))
    assert second_result.recovery == RecoveryOutcome(P1, 1, 3, 4, 1)
    assert table.state.players[P1].health == 4
    _assert_rejected_without_change(table, table.use_peach(P1, third.id), "wounded user")
    assert second_result.status == "healed" and _discard(table) == (first.id, second.id)

    # A zero-health player is not treated as a valid play-phase recovery target.
    table.runtime.change_health(P2, -4, reason="test setup: not a formal dying flow")
    _assert_rejected_without_change(table, table.use_peach(P2, peach.id), "own entered play phase")
    table.enter_play(2, P2)
    _assert_rejected_without_change(table, table.use_peach(P2, peach.id), "wounded user")


def test_insight_draws_the_top_two_target_cards_without_decisions_or_recycling() -> None:
    table = _table()
    insight = _one(build_target_deck(), INSIGHT)
    extra_evade = _named(build_target_deck(), EVADE)[0]
    _give(table, P1, extra_evade, insight)
    deck_before = table.state.cards_in(ZoneRef(ZoneKind.DECK))
    expected = deck_before[:2]
    assert insight.id not in expected
    table.enter_play(1, P1)

    result = drive(table.runtime, table.use_insight(P1, insight.id))

    assert result == BasicUseResult("drawn", P1, insight.id, (P1,), drawn=expected)
    assert result.damage is None and result.recovery is None and result.response_card is None
    assert table.state.hand(P1) == (extra_evade.id, *expected)
    assert table.state.cards_in(ZoneRef(ZoneKind.DECK)) == deck_before[2:]
    assert _discard(table) == (insight.id,) and _processing(table) == ()
    assert table.state.players[P1].health == 4 and table.state.players[P2].health == 4
    assert _timings(table) == ["cards_moved", "cards_moved", "cards_drawn"]
    assert _decisions(table) == []
    assert not any(isinstance(record, InvocationRecord) for record in table.recorder.records)


def test_insight_rejects_nullify_availability_or_short_deck_before_committing() -> None:
    deck = build_target_deck()
    insight = _one(deck, INSIGHT)
    nullify = _one(deck, NULLIFY)
    table = _table()
    _give(table, P1, insight)
    _give(table, P2, nullify)
    table.enter_play(1, P1)
    _assert_rejected_without_change(
        table, table.use_insight(P1, insight.id), "无懈可击 response is outside"
    )
    # Held by the user is also fail-closed; no nullification response is modeled.
    table.state.move_cards((nullify.id,), ZoneRef(ZoneKind.HAND, P1))
    _assert_rejected_without_change(
        table, table.use_insight(P1, insight.id), "无懈可击 response is outside"
    )
    assert table.state.cards_in(ZoneRef(ZoneKind.DISCARD)) == () and _timings(table) == []

    short = _table(deck=build_target_deck())
    short_insight = _one(build_target_deck(), INSIGHT)
    _give(short, P1, short_insight)
    short.enter_play(1, P1)
    remaining = short.state.cards_in(ZoneRef(ZoneKind.DECK))
    assert len(remaining) == 160
    # Plenty of discard material exists, but this slice deliberately has no recycle rule.
    short.state.move_cards(remaining[1:], ZoneRef(ZoneKind.DISCARD))
    assert len(short.state.cards_in(ZoneRef(ZoneKind.DECK))) == 1
    _assert_rejected_without_change(
        short, short.use_insight(P1, short_insight.id), "two cards already in the deck; no recycle"
    )
    assert short.state.hand(P1) == (short_insight.id,) and _processing(short) == ()
    assert len(short.state.cards_in(ZoneRef(ZoneKind.DECK))) == 1
    assert _timings(short) == [] and _decisions(short) == []
