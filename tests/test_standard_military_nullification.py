"""Candidate nested 无懈可击 responses on the target-deck prototype.

These tests exercise physical cards, opaque decisions and typed prototype
results. They are engine behavior evidence, not formal rule coverage.
"""

from __future__ import annotations

from collections.abc import Callable

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation, VisibleCard
from sgs.contracts.trace import InvocationRecord
from sgs.engine.errors import DecisionRejectedError
from sgs.engine.state import Card, ZoneKind, ZoneRef
from sgs.rules.domain import describe
from sgs.rules.standard_military import build_target_deck
from sgs.simulation.standard_military_basic_use import (
    INSIGHT,
    NULLIFY,
    PEACH,
    PROTOTYPE_RULES_VERSION,
    SLASH,
    WINE,
    BasicUseResult,
    NullificationUse,
    UseRejected,
)
from tests.helpers import drive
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
    _timings,
)

Responder = Callable[[Observation, DecisionRequest, ChoiceView], Selection]
NULLIFY_REASON = "standard_military.prototype/nullify"
NULLIFY_PROMPT = "请选择要使用的【无懈可击】"


def _choose(view: ChoiceView, card: Card) -> Selection:
    """Select the visible option whose public label names this physical card."""

    assert view.kind == "optional" and len(view.children) == 1
    options = view.children[0]
    assert options.kind == "options" and options.prompt == NULLIFY_PROMPT
    label = f"使用{describe(card)}"
    matches = [option for option in options.options if option.label == label]
    assert len(matches) == 1, [option.label for option in options.options]
    return Selection("some", items=(pick(matches[0].handle),))


def test_actual_nullify_cancels_insight_keeps_cards_and_records_private_choice() -> None:
    deck = build_target_deck()
    insight = _one(deck, INSIGHT)
    nullifiers = _named(deck, NULLIFY)
    used = nullifiers[0]
    retained_evade = _one(deck, "闪")
    retained_peach, held_elsewhere = _named(deck, PEACH)[:2]
    seen: list[tuple[Observation, DecisionRequest, ChoiceView, Selection]] = []

    def answer(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        assert observation.observer == P2 and request.context.player == P2
        assert request.context.reason == NULLIFY_REASON
        assert view.kind == "optional"
        assert view.prompt == "是否使用一张【无懈可击】抵消【无中生有】？"
        inner = view.children[0]
        assert inner.kind == "options" and inner.prompt == NULLIFY_PROMPT
        assert [option.label for option in inner.options] == [f"使用{describe(used)}"]
        selected = _choose(view, used)
        seen.append((observation, request, view, selected))
        return selected

    table = _table(answer)
    _give(table, P1, retained_evade, insight)
    _give(table, P2, used, retained_peach)
    _give(table, P3, held_elsewhere)
    deck_before = table.state.cards_in(ZoneRef(ZoneKind.DECK))
    table.enter_play(1, P1)

    result = drive(table.runtime, table.use_insight(P1, insight.id))

    assert result == BasicUseResult(
        "nullified",
        P1,
        insight.id,
        (P1,),
        nullifications=(NullificationUse(P2, used.id, insight.id, effective=True),),
    )
    assert result.damage is None and result.response_card is None
    assert result.recovery is None and result.drawn == ()
    assert table.state.players[P1].health == 4 and table.state.players[P2].health == 4
    assert table.state.hand(P1) == (retained_evade.id,)
    assert table.state.hand(P2) == (retained_peach.id,)
    assert table.state.hand(P3) == (held_elsewhere.id,)
    assert table.state.cards_in(ZoneRef(ZoneKind.DECK)) == deck_before
    assert _processing(table) == () and _discard(table) == (used.id, insight.id)
    assert table.runtime.rules_version == PROTOTYPE_RULES_VERSION
    assert table.rules.skills == {} and table.state.players[P1].skills == []
    # Only moves occur: commit insight, commit Wuxie, resolve nested Wuxie, discard insight.
    assert _timings(table) == ["cards_moved", "cards_moved", "cards_moved", "cards_moved"]
    assert not any(isinstance(record, InvocationRecord) for record in table.recorder.records)

    [(observation, request, view, selected)] = seen
    assert (request.context.turn, request.context.phase) == (1, "play")
    assert request.context.source_skill is None and request.context.invocation_id is None
    assert request.context.event_id is None
    assert observation.observer == P2 and observation.active_player == P1
    assert observation.alive == (P1, P2, P3)
    assert observation.processing == (
        VisibleCard(insight.id, insight.name, insight.suit, insight.rank, kind=insight.kind),
    )
    own = next(player for player in observation.players if player.id == P2)
    assert own.hand == tuple(
        VisibleCard(card.id, card.name, card.suit, card.rank, kind=card.kind)
        for card in (used, retained_peach)
    )
    for player in observation.players:
        if player.id != P2:
            assert player.hand is None and player.hand_count > 0
    [inner] = view.children
    handles = [option.handle for option in inner.options]
    assert len(handles) == 1 and handles[0].startswith("d1:")
    assert handles[0] not in {str(used.id), used.name}
    [decision] = _decisions(table)
    assert (decision.player, decision.context, decision.accepted) == (P2, NULLIFY_REASON, True)
    assert decision.view == view and decision.selected == selected
    assert decision.source_skill is None and decision.invocation_id is None
    assert decision.event_id is None


def test_two_level_chain_cancels_the_wuxie_restores_draw_and_resolves_lifo() -> None:
    deck = build_target_deck()
    insight = _one(deck, INSIGHT)
    first, second = _named(deck, NULLIFY)[:2]
    asked: list[tuple[Observation, DecisionRequest, ChoiceView, Selection]] = []

    def answer(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        assert request.context.reason == NULLIFY_REASON
        if observation.observer == P2:
            assert view.prompt == "是否使用一张【无懈可击】抵消【无中生有】？"
            assert observation.processing == (
                VisibleCard(
                    insight.id, insight.name, insight.suit, insight.rank, kind=insight.kind
                ),
            )
            selected = _choose(view, first)
        else:
            assert observation.observer == P3
            assert view.prompt == "是否使用一张【无懈可击】抵消【无懈可击】？"
            assert observation.processing == (
                VisibleCard(
                    insight.id, insight.name, insight.suit, insight.rank, kind=insight.kind
                ),
                VisibleCard(first.id, first.name, first.suit, first.rank, kind=first.kind),
            )
            selected = _choose(view, second)
        asked.append((observation, request, view, selected))
        return selected

    table = _table(answer)
    _give(table, P1, insight)
    _give(table, P2, first)
    _give(table, P3, second)
    deck_before = table.state.cards_in(ZoneRef(ZoneKind.DECK))
    expected = deck_before[:2]
    table.enter_play(1, P1)

    result = drive(table.runtime, table.use_insight(P1, insight.id))

    assert result.status == "drawn"
    assert result.drawn == expected and result.nullifications == (
        NullificationUse(P2, first.id, insight.id, effective=False),
        NullificationUse(P3, second.id, first.id, effective=True),
    )
    assert result.targets == (P1,) and result.damage is None and result.recovery is None
    assert result.response_card is None
    assert table.state.hand(P1) == expected and table.state.hand(P2) == ()
    assert table.state.hand(P3) == ()
    assert table.state.cards_in(ZoneRef(ZoneKind.DECK)) == deck_before[2:]
    assert table.state.players[P1].health == 4
    assert _processing(table) == ()
    # A countered Wuxie still goes to discard, after the Wuxie that countered it.
    # The trick itself settles last, after its successful draw effect.
    assert _discard(table) == (second.id, first.id, insight.id)
    assert _timings(table) == [
        "cards_moved",
        "cards_moved",
        "cards_moved",
        "cards_moved",
        "cards_moved",
        "cards_moved",
        "cards_drawn",
        "cards_moved",
    ]
    decisions = _decisions(table)
    assert [(record.player, record.accepted) for record in decisions] == [(P2, True), (P3, True)]
    assert [record.selected for record in decisions] == [selected for _, _, _, selected in asked]
    assert [request.context.player for _, request, _, _ in asked] == [P2, P3]


def test_three_level_chain_alternates_effectiveness_and_decline_can_respond_nested() -> None:
    deck = build_target_deck()
    insight = _one(deck, INSIGHT)
    first, second, third = _named(deck, NULLIFY)[:3]
    script: list[tuple[PlayerId, Card | None, int]] = [
        (P1, None, 1),
        (P2, first, 1),
        (P1, second, 2),
        (P3, third, 3),
    ]
    index = 0

    def answer(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        nonlocal index
        player, card, processing_count = script[index]
        index += 1
        assert observation.observer == player and request.context.player == player
        assert request.context.reason == NULLIFY_REASON
        assert len(observation.processing) == processing_count
        if card is None:
            # P1 holds a real Wuxie but declines this outer window.
            assert observation.observer == P1
            assert view.prompt == "是否使用一张【无懈可击】抵消【无中生有】？"
            return Selection("none")
        expected_target = INSIGHT if card is first else NULLIFY
        assert view.prompt == f"是否使用一张【无懈可击】抵消【{expected_target}】？"
        assert observation.processing[-1].name == (INSIGHT if card is first else NULLIFY)
        return _choose(view, card)

    table = _table(answer)
    _give(table, P1, insight, second)
    _give(table, P2, first)
    _give(table, P3, third)
    table.enter_play(1, P1)

    result = drive(table.runtime, table.use_insight(P1, insight.id))

    assert result.status == "nullified" and result.drawn == ()
    assert result.nullifications == (
        NullificationUse(P2, first.id, insight.id, effective=True),
        NullificationUse(P1, second.id, first.id, effective=False),
        NullificationUse(P3, third.id, second.id, effective=True),
    )
    assert index == 4
    assert table.state.hand(P1) == () and table.state.hand(P2) == () and table.state.hand(P3) == ()
    assert _processing(table) == ()
    # Innermost effective Wuxie was committed last and resolves first.
    assert _discard(table) == (third.id, second.id, first.id, insight.id)
    assert _timings(table) == ["cards_moved"] * 8
    decisions = _decisions(table)
    assert [(record.player, record.accepted) for record in decisions] == [
        (P1, True),
        (P2, True),
        (P1, True),
        (P3, True),
    ]
    assert decisions[0].selected == Selection("none")


def test_user_may_use_own_physical_nullify_on_own_insight() -> None:
    deck = build_target_deck()
    insight = _one(deck, INSIGHT)
    used = _named(deck, NULLIFY)[0]
    retained = _one(deck, "闪")
    seen: list[PlayerId] = []

    def answer(observation: Observation, _request: DecisionRequest, view: ChoiceView) -> Selection:
        seen.append(observation.observer)
        assert view.prompt == "是否使用一张【无懈可击】抵消【无中生有】？"
        assert observation.processing == (
            VisibleCard(insight.id, insight.name, insight.suit, insight.rank, kind=insight.kind),
        )
        own = next(player for player in observation.players if player.id == P1)
        assert own.hand is not None and [card.id for card in own.hand] == [retained.id, used.id]
        return _choose(view, used)

    table = _table(answer)
    _give(table, P1, retained, insight, used)
    table.enter_play(1, P1)

    result = drive(table.runtime, table.use_insight(P1, insight.id))

    assert seen == [P1]
    assert result.status == "nullified"
    assert result.nullifications == (NullificationUse(P1, used.id, insight.id, effective=True),)
    assert result.drawn == () and result.damage is None and result.recovery is None
    assert table.state.hand(P1) == (retained.id,)
    assert _discard(table) == (used.id, insight.id) and _processing(table) == ()
    assert len(_decisions(table)) == 1


def test_multiple_nullifiers_are_own_opaque_options_and_only_selected_card_is_used() -> None:
    deck = build_target_deck()
    insight = _one(deck, INSIGHT)
    first, second = _named(deck, NULLIFY)[:2]
    peach = _named(deck, PEACH)[0]
    seen: list[tuple[Observation, ChoiceView, Selection]] = []

    def answer(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        assert observation.observer == P2 and request.context.reason == NULLIFY_REASON
        [inner] = view.children
        assert inner.kind == "options" and inner.prompt == NULLIFY_PROMPT
        own = next(player for player in observation.players if player.id == P2)
        for player in observation.players:
            if player.id != P2:
                assert player.hand is None and player.hand_count == 0
        if not seen:
            assert view.kind == "optional"
            assert view.prompt == "是否使用一张【无懈可击】抵消【无中生有】？"
            assert [option.label for option in inner.options] == [
                f"使用{describe(first)}",
                f"使用{describe(second)}",
            ]
            handles = [option.handle for option in inner.options]
            assert len(set(handles)) == 2 and all(handle.startswith("d1:") for handle in handles)
            assert not set(handles) & {str(first.id), str(second.id), first.name, second.name}
            assert own.hand == tuple(
                VisibleCard(card.id, card.name, card.suit, card.rank, kind=card.kind)
                for card in (first, peach, second)
            )
            selected = Selection("some", items=(pick(inner.options[1].handle),))
            seen.append((observation, view, selected))
            return selected
        # The nested window around the just-used second Wuxie offers P2's
        # remaining first Wuxie again; P2 declines so its own use takes effect.
        assert observation.processing == (
            VisibleCard(insight.id, insight.name, insight.suit, insight.rank, kind=insight.kind),
            VisibleCard(second.id, second.name, second.suit, second.rank, kind=second.kind),
        )
        assert view.prompt == "是否使用一张【无懈可击】抵消【无懈可击】？"
        assert [option.label for option in inner.options] == [f"使用{describe(first)}"]
        assert own.hand == tuple(
            VisibleCard(card.id, card.name, card.suit, card.rank, kind=card.kind)
            for card in (first, peach)
        )
        return Selection("none")

    table = _table(answer)
    _give(table, P1, insight)
    _give(table, P2, first, peach, second)
    table.enter_play(1, P1)

    result = drive(table.runtime, table.use_insight(P1, insight.id))

    assert result.status == "nullified"
    assert result.nullifications == (NullificationUse(P2, second.id, insight.id, effective=True),)
    assert table.state.hand(P2) == (first.id, peach.id)
    assert table.state.hand(P1) == ()
    assert _discard(table) == (second.id, insight.id) and _processing(table) == ()
    decisions = _decisions(table)
    assert [(record.player, record.accepted) for record in decisions] == [(P2, True), (P2, True)]
    [(_, view, selected)] = seen
    assert decisions[0].view == view and decisions[0].selected == selected
    assert decisions[1].selected == Selection("none")


def test_all_living_nullify_holders_decline_in_order_and_keep_cards_then_draw() -> None:
    deck = build_target_deck()
    insight = _one(deck, INSIGHT)
    first, second = _named(deck, NULLIFY)[:2]
    asked: list[tuple[Observation, DecisionRequest, ChoiceView]] = []

    def answer(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        assert request.context.reason == NULLIFY_REASON
        assert view.prompt == "是否使用一张【无懈可击】抵消【无中生有】？"
        assert observation.processing == (
            VisibleCard(insight.id, insight.name, insight.suit, insight.rank, kind=insight.kind),
        )
        asked.append((observation, request, view))
        return Selection("none")

    table = _table(answer)
    _give(table, P1, insight)
    _give(table, P2, first)
    _give(table, P3, second)
    deck_before = table.state.cards_in(ZoneRef(ZoneKind.DECK))
    expected = deck_before[:2]
    table.enter_play(1, P1)

    result = drive(table.runtime, table.use_insight(P1, insight.id))

    assert result.status == "drawn" and result.drawn == expected and result.nullifications == ()
    assert [observation.observer for observation, _, _ in asked] == [P2, P3]
    assert table.state.hand(P1) == expected
    assert table.state.hand(P2) == (first.id,) and table.state.hand(P3) == (second.id,)
    assert _discard(table) == (insight.id,) and _processing(table) == ()
    assert table.state.cards_in(ZoneRef(ZoneKind.DECK)) == deck_before[2:]
    assert _timings(table) == ["cards_moved", "cards_moved", "cards_drawn", "cards_moved"]
    decisions = _decisions(table)
    assert [(record.player, record.selected) for record in decisions] == [
        (P2, Selection("none")),
        (P3, Selection("none")),
    ]


def test_nullify_window_starts_at_current_turn_player_and_wraps_living_seats() -> None:
    deck = build_target_deck()
    insight = _one(deck, INSIGHT)
    first, second = _named(deck, NULLIFY)[:2]
    asked: list[tuple[PlayerId, str]] = []

    def answer(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        assert request.context.reason == NULLIFY_REASON
        asked.append((observation.observer, view.prompt))
        return Selection("none")

    table = _table(answer)
    _give(table, P1, first)
    _give(table, P2, insight)
    _give(table, P3, second)
    deck_before = table.state.cards_in(ZoneRef(ZoneKind.DECK))
    expected = deck_before[:2]
    # P2 is the current turn player and the user. P2 has no Wuxie; the
    # ascending-seat counterclockwise ring is P2 -> P3 -> P1, not P1 -> P2 -> P3.
    table.enter_play(2, P2)

    result = drive(table.runtime, table.use_insight(P2, insight.id))

    assert result.status == "drawn" and result.user == P2 and result.drawn == expected
    assert asked == [
        (P3, "是否使用一张【无懈可击】抵消【无中生有】？"),
        (P1, "是否使用一张【无懈可击】抵消【无中生有】？"),
    ]
    assert table.state.hand(P1) == (first.id,) and table.state.hand(P3) == (second.id,)
    assert table.state.hand(P2) == expected
    assert table.state.cards_in(ZoneRef(ZoneKind.DECK)) == deck_before[2:]
    assert _discard(table) == (insight.id,) and _processing(table) == ()


def test_forged_outer_nullify_answer_is_rejected_without_fabricated_response() -> None:
    deck = build_target_deck()
    insight = _one(deck, INSIGHT)
    held = _named(deck, NULLIFY)[0]
    table = _table(
        lambda *_args: Selection("some", items=(Selection("option", handle="d1:forged"),))
    )
    _give(table, P1, insight)
    _give(table, P2, held)
    deck_before = table.state.cards_in(ZoneRef(ZoneKind.DECK))
    table.enter_play(1, P1)

    with pytest.raises(DecisionRejectedError):
        drive(table.runtime, table.use_insight(P1, insight.id))

    assert table.state.players[P1].health == 4 and table.state.players[P2].health == 4
    assert table.state.hand(P1) == () and table.state.hand(P2) == (held.id,)
    assert _processing(table) == (insight.id,) and _discard(table) == ()
    assert table.state.cards_in(ZoneRef(ZoneKind.DECK)) == deck_before
    assert _timings(table) == ["cards_moved"]
    [decision] = _decisions(table)
    assert decision.player == P2 and not decision.accepted and decision.rejection_reason
    assert decision.selected is not None and decision.context == NULLIFY_REASON
    # A committed trick is not rolled back when the response fails. No later
    # prototype action may reinterpret the processing card as still in hand.
    count = len(table.recorder.records)
    with pytest.raises(UseRejected, match="no workflow for cards left in processing"):
        drive(table.runtime, table.use_insight(P1, insight.id))
    assert len(table.recorder.records) == count


def test_forged_nested_nullify_answer_leaves_outer_use_committed_and_fails_closed() -> None:
    deck = build_target_deck()
    insight = _one(deck, INSIGHT)
    first, second = _named(deck, NULLIFY)[:2]
    # P2 accepts the outer Wuxie by a real handle; P3 then forges its nested answer.
    accepted: list[Selection] = []

    def answer(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        if observation.observer == P2:
            selected = _choose(view, first)
            accepted.append(selected)
            return selected
        assert observation.observer == P3 and request.context.reason == NULLIFY_REASON
        assert [card.id for card in observation.processing] == [insight.id, first.id]
        return Selection("some", items=(Selection("option", handle="d2:forged"),))

    table = _table(answer)
    _give(table, P1, insight)
    _give(table, P2, first)
    _give(table, P3, second)
    deck_before = table.state.cards_in(ZoneRef(ZoneKind.DECK))
    table.enter_play(1, P1)

    with pytest.raises(DecisionRejectedError):
        drive(table.runtime, table.use_insight(P1, insight.id))

    assert table.state.hand(P1) == () and table.state.hand(P2) == ()
    assert table.state.hand(P3) == (second.id,)
    assert _processing(table) == (insight.id, first.id) and _discard(table) == ()
    assert table.state.cards_in(ZoneRef(ZoneKind.DECK)) == deck_before
    assert _timings(table) == ["cards_moved", "cards_moved"]
    decisions = _decisions(table)
    assert [(record.player, record.accepted) for record in decisions] == [(P2, True), (P3, False)]
    assert accepted and decisions[0].selected == accepted[0]
    assert decisions[1].rejection_reason and decisions[1].selected is not None
    count = len(table.recorder.records)
    with pytest.raises(UseRejected, match="no workflow for cards left in processing"):
        drive(table.runtime, table.use_insight(P1, insight.id))
    assert len(table.recorder.records) == count


def test_nullified_insight_leaves_table_usable_without_consuming_wine_or_slash_use() -> None:
    deck = build_target_deck()
    insight = _one(deck, INSIGHT)
    wine = _named(deck, WINE)[0]
    slash = _named(deck, SLASH)[0]
    used = _named(deck, NULLIFY)[0]
    asked: list[object] = []

    def answer(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        assert request.context.reason == NULLIFY_REASON
        asked.append(observation.observer)
        return _choose(view, used)

    table = _table(answer)
    _give(table, P1, wine, insight, slash)
    _give(table, P2, used)
    table.enter_play(1, P1)

    armed = drive(table.runtime, table.use_wine(P1, wine.id))
    canceled = drive(table.runtime, table.use_insight(P1, insight.id))
    damaged = drive(table.runtime, table.use_slash(P1, slash.id, P2))

    assert armed.status == "wine_armed" and canceled.status == "nullified"
    assert canceled.drawn == () and asked == [P2]
    assert damaged.status == "damaged" and damaged.damage is not None
    assert damaged.damage.requested == 2 and damaged.damage.dealt == 2
    assert table.state.players[P2].health == 2 and table.state.players[P1].health == 4
    assert _processing(table) == ()
    assert _discard(table) == (wine.id, used.id, insight.id, slash.id)
    assert [record.context for record in _decisions(table)] == [NULLIFY_REASON]


def test_decline_recorded_as_accepted_does_not_mark_or_move_cards() -> None:
    # Guard the distinction between an accepted "no response" and a commitment.
    deck = build_target_deck()
    insight = _one(deck, INSIGHT)
    held = _named(deck, NULLIFY)[0]
    table = _table(lambda *_args: Selection("none"))
    _give(table, P1, insight)
    _give(table, P2, held)
    table.enter_play(1, P1)

    result = drive(table.runtime, table.use_insight(P1, insight.id))

    assert result.status == "drawn" and result.nullifications == ()
    assert table.state.hand(P2) == (held.id,)
    [decision] = _decisions(table)
    assert decision.accepted and decision.selected == Selection("none")
    assert decision.player == P2


def test_wrong_physical_card_or_phase_cannot_start_nullification() -> None:
    deck = build_target_deck()
    insight = _one(deck, INSIGHT)
    other_insight = _named(deck, INSIGHT)[1]
    nullify = _named(deck, NULLIFY)[0]
    table = _table()
    _give(table, P1, insight, nullify)
    _give(table, P2, other_insight)

    # No entered play phase: rejected before any Wuxie window opens.
    before = table.state.snapshot()
    count = len(table.recorder.records)
    with pytest.raises(UseRejected, match="own entered play phase"):
        drive(table.runtime, table.use_insight(P1, insight.id))
    assert table.state.snapshot() == before and len(table.recorder.records) == count

    table.enter_play(1, P1)
    # Another living player's 无中生有 is not usable by P1.
    before = table.state.snapshot()
    count = len(table.recorder.records)
    with pytest.raises(UseRejected, match="not in the user's hand"):
        drive(table.runtime, table.use_insight(P1, other_insight.id))
    assert table.state.snapshot() == before and len(table.recorder.records) == count
    # A physical Wuxie is only offered by its own response window, never as
    # a proactive play-phase 无中生有 or any other basic action.
    before = table.state.snapshot()
    count = len(table.recorder.records)
    with pytest.raises(UseRejected, match="requires a physical 无中生有"):
        drive(table.runtime, table.use_insight(P1, nullify.id))
    assert table.state.snapshot() == before and len(table.recorder.records) == count
    assert table.state.hand(P1) == (insight.id, nullify.id)
    assert table.state.hand(P2) == (other_insight.id,)
    assert _decisions(table) == [] and _timings(table) == []
