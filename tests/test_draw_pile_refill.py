"""Historical short-draw-pile refill behavior on the shared domain path."""

from __future__ import annotations

import pytest

from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.trace import EventRecord
from sgs.engine.randomness import SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import Card, ZoneKind, ZoneRef
from sgs.rules.domain import RuleContext, RuleViolation
from sgs.rules.domain.deck import (
    can_refill_draw_pile,
    draw_with_recycle,
    ensure_deck_has_card,
)
from sgs.rules.outcome import GameDraw
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import build_runtime, drive

P1 = PlayerId(1)
DECK = ZoneRef(ZoneKind.DECK)
DISCARD = ZoneRef(ZoneKind.DISCARD)


def _cards(count: int) -> tuple[Card, ...]:
    suits = ("spade", "heart", "club", "diamond")
    return tuple(
        Card(CardId(index), "杀", suits[(index - 1) % len(suits)], ((index - 1) % 13) + 1)
        for index in range(1, count + 1)
    )


def _runtime() -> tuple[GameRuntime, RuleContext, MemoryRecorder]:
    runtime, _rules, recorder = build_runtime(
        cards=_cards(7),
        hands={1: (1,)},
        seed=41,
    )
    return runtime, RuleContext.wrap(runtime), recorder


def test_refill_keeps_existing_top_and_places_only_shuffled_discard_below() -> None:
    runtime, ctx, _recorder = _runtime()
    state = runtime.state
    deck = state.cards_in(DECK)
    top = deck[0]
    state.move_cards(deck[1:], DISCARD, placement="append")
    assert state.cards_in(DECK) == (top,)
    discard_ids = set(state.cards_in(DISCARD))
    assert can_refill_draw_pile(state, 3)

    drawn = drive(runtime, draw_with_recycle(ctx, P1, 3, reason="rule-audit/refill"))

    assert len(drawn) == 3 and drawn[0] == top
    assert set(drawn[1:]) <= discard_ids
    assert state.hand(P1) == (CardId(1), *drawn)
    assert set(state.cards_in(DECK)) == discard_ids - set(drawn[1:])
    assert state.cards_in(DISCARD) == ()
    assert state.invariant_violations() == []


def test_empty_deck_shuffles_discard_and_replays_with_same_seed() -> None:
    outcomes = []
    for _ in range(2):
        runtime, ctx, _recorder = _runtime()
        state = runtime.state
        state.move_cards(state.cards_in(DECK), DISCARD, placement="append")
        assert can_refill_draw_pile(state, 2)
        drawn = drive(runtime, draw_with_recycle(ctx, P1, 2, reason="rule-audit/empty"))
        outcomes.append((drawn, state.cards_in(DECK), state.hand(P1)))
        assert state.cards_in(DISCARD) == ()
        assert state.invariant_violations() == []
    assert outcomes[0] == outcomes[1]
    assert len(outcomes[0][0]) == 2 and len(outcomes[0][1]) == 4


def test_refill_permutation_is_computed_only_from_discard_below_existing_top() -> None:
    class RecordingChance:
        def __init__(self, seed: int) -> None:
            self.inner = SeededChanceOracle(seed)
            self.calls: list[tuple[str, int, int, str, int]] = []

        def answer(self, stream: str, lower: int, upper: int, purpose: str) -> int:
            value = self.inner.answer(stream, lower, upper, purpose)
            self.calls.append((stream, lower, upper, purpose, value))
            return value

    runtime, ctx, _recorder = _runtime()
    state = runtime.state
    deck = state.cards_in(DECK)
    top = deck[0]
    state.move_cards(deck[1:], DISCARD, placement="append")
    original_bottom = list(state.cards_in(DISCARD))
    chance = RecordingChance(41)
    runtime._chance_oracle = chance

    drawn = drive(runtime, draw_with_recycle(ctx, P1, 2, reason="rule-audit/refill-two"))

    shuffle_calls = [call for call in chance.calls if call[0] == "shuffle:discard"]
    assert [call[2] for call in shuffle_calls] == list(range(len(original_bottom) - 1, 0, -1))
    assert all(call[1] == 0 and call[3] == "牌堆不足时重洗弃牌堆" for call in shuffle_calls)
    expected = list(original_bottom)
    for _, _, upper, _, value in shuffle_calls:
        expected[upper], expected[value] = expected[value], expected[upper]
    assert drawn == (top, expected[0])
    assert state.cards_in(DECK) == tuple(expected[1:])


def test_insufficient_draw_and_discard_piles_end_game_in_draw_without_mutation() -> None:
    runtime, ctx, recorder = _runtime()
    state = runtime.state
    deck = state.cards_in(DECK)
    state.move_cards(deck[:-1], ZoneRef(ZoneKind.HAND, P1), placement="append")
    assert len(state.cards_in(DECK)) == 1 and state.cards_in(DISCARD) == ()
    assert not can_refill_draw_pile(state, 2)
    before = state.snapshot()
    records = len(recorder.records)

    outcome = drive(runtime, draw_with_recycle(ctx, P1, 2, reason="rule-audit/exhausted"))

    assert state.snapshot() == before
    assert outcome == GameDraw(
        reason="draw_piles_insufficient",
        requested_cards=2,
        available_cards=1,
        purpose="rule-audit/exhausted",
    )
    assert runtime.terminal == outcome
    added = recorder.records[records:]
    assert len(added) == 1
    assert isinstance(added[0], EventRecord)
    assert added[0].timing == "game.draw" and added[0].status == "completed"


def test_ensure_deck_has_card_refills_empty_deck_and_draws_when_both_empty() -> None:
    runtime, ctx, _recorder = _runtime()
    state = runtime.state
    state.move_cards(state.cards_in(DECK), DISCARD, placement="append")
    drive(runtime, ensure_deck_has_card(ctx))
    assert len(state.cards_in(DECK)) == len(state.cards) - 1
    assert state.cards_in(DISCARD) == ()

    empty_runtime, empty_ctx, _empty_recorder = _runtime()
    empty_state = empty_runtime.state
    empty_state.move_cards(empty_state.cards_in(DECK), ZoneRef(ZoneKind.HAND, P1))
    before = empty_state.snapshot()
    outcome = drive(empty_runtime, ensure_deck_has_card(empty_ctx))
    assert outcome == GameDraw(
        reason="draw_piles_insufficient",
        requested_cards=1,
        available_cards=0,
        purpose="judgment needs a draw-pile card",
    )
    assert empty_runtime.terminal == outcome
    assert empty_state.snapshot() == before


def test_dead_player_cannot_draw_or_obtain_draw_action() -> None:
    runtime, ctx, recorder = _runtime()
    state = runtime.state
    runtime.set_alive(P1, False, reason="dead draw probe")
    before = state.snapshot()
    records = len(recorder.records)
    action = ctx.draw_with_recycle(P1, 1, reason="rule-audit/dead-draw")

    assert not action.available()
    with pytest.raises(RuleViolation, match="dead player"):
        drive(runtime, action)
    with pytest.raises(RuleViolation, match="dead player"):
        drive(
            runtime,
            draw_with_recycle(ctx, P1, 1, reason="rule-audit/dead-draw-direct"),
        )
    assert state.snapshot() == before
    assert len(recorder.records) == records
