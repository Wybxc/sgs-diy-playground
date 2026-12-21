"""Candidate hidden-hand 过河拆桥/顺手牵羊 settlement, not formal coverage."""

from __future__ import annotations

from collections.abc import Awaitable
from typing import Any

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation, VisibleCard
from sgs.contracts.trace import InvocationRecord
from sgs.engine.errors import DecisionRejectedError
from sgs.engine.state import Card
from sgs.rules.domain import describe
from sgs.rules.standard_military import build_target_deck
from sgs.simulation.standard_military_basic_use import (
    DISMANTLE,
    DUEL,
    EVADE,
    FIRE_SLASH,
    NULLIFY,
    PEACH,
    PROTOTYPE_RULES_VERSION,
    SLASH,
    SNATCH,
    THUNDER_SLASH,
    WINE,
    BasicUsePrototype,
    BasicUseResult,
    NullificationUse,
    UseRejected,
)
from tests.helpers import drive
from tests.test_standard_military_basic_use import (
    P1,
    P2,
    P3,
    P4,
    _decisions,
    _discard,
    _give,
    _named,
    _one,
    _processing,
    _table,
    _timings,
)

DISMANTLE_REASON = "standard_military.prototype/dismantle_hand"
SNATCH_REASON = "standard_military.prototype/snatch_hand"
NULLIFY_REASON = "standard_military.prototype/nullify"
HIDDEN_LABEL = "目标的一张暗置手牌"
DISMANTLE_PROMPT = "请选择要弃置的目标手牌"
SNATCH_PROMPT = "请选择要获得的目标手牌"


def _visible(card: Card) -> VisibleCard:
    return VisibleCard(card.id, card.name, card.suit, card.rank, kind=card.kind)


def _pick_hidden(view: ChoiceView, *, prompt: str, count: int, index: int) -> Selection:
    """Pick a face-down target hand card by its per-decision opaque handle."""

    assert view.kind == "options" and view.prompt == prompt
    assert len(view.options) == count
    assert [option.label for option in view.options] == [HIDDEN_LABEL] * count
    assert all(option.detail == "" and option.action is None for option in view.options)
    handles = [option.handle for option in view.options]
    assert len(set(handles)) == count
    assert all(handle.startswith("d") for handle in handles)
    return pick(view.options[index].handle)


def _assert_rejected_without_change(
    table: BasicUsePrototype, request: Awaitable[Any], pattern: str
) -> None:
    before = table.state.snapshot()
    count = len(table.recorder.records)
    with pytest.raises(UseRejected, match=pattern):
        drive(table.runtime, request)
    assert table.state.snapshot() == before and len(table.recorder.records) == count


def _pick_nullify(observation: Observation, view: ChoiceView, target: str) -> Selection:
    assert view.kind == "optional"
    assert view.prompt == f"是否使用一张【无懈可击】抵消【{target}】？"
    [inner] = view.children
    assert inner.kind == "options" and inner.prompt == "请选择要使用的【无懈可击】"
    assert len(observation.processing) >= 1
    return Selection("some", items=(pick(inner.options[0].handle),))


def test_dismantle_chooses_hidden_target_hand_card_and_discards_only_that_card() -> None:
    deck = build_target_deck()
    trick = _one(deck, DISMANTLE)
    retained = _named(deck, PEACH)[0]
    target_first = _named(deck, EVADE)[0]
    target_second = _named(deck, SLASH)[0]
    seen: list[tuple[Observation, DecisionRequest, ChoiceView, Selection]] = []

    def answer(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        assert observation.observer == P1 and request.context.player == P1
        assert request.context.reason == DISMANTLE_REASON
        selected = _pick_hidden(view, prompt=DISMANTLE_PROMPT, count=2, index=1)
        handles = [option.handle for option in view.options]
        hidden_values = {
            str(target_first.id),
            str(target_second.id),
            target_first.name,
            target_second.name,
            describe(target_first),
            describe(target_second),
        }
        assert not any(value in handle for handle in handles for value in hidden_values)
        assert all(option.label == HIDDEN_LABEL for option in view.options)
        own = next(player for player in observation.players if player.id == P1)
        assert own.hand == (_visible(retained),)
        others = [player for player in observation.players if player.id != P1]
        assert [(player.hand, player.hand_count) for player in others] == [
            (None, 2),
            (None, 0),
        ]
        assert observation.processing == (_visible(trick),)
        seen.append((observation, request, view, selected))
        return selected

    table = _table(answer)
    _give(table, P1, retained, trick)
    _give(table, P2, target_first, target_second)
    table.enter_play(1, P1)

    result = drive(table.runtime, table.use_dismantle(P1, trick.id, P2))

    assert result == BasicUseResult(
        "discarded", P1, trick.id, (P2,), target_hand_card=target_second.id
    )
    assert result.damage is None and result.response_card is None
    assert result.recovery is None and result.drawn == ()
    assert result.nullifications == () and result.duel_slashes == ()
    assert table.runtime.rules_version == PROTOTYPE_RULES_VERSION
    assert table.rules.skills == {} and table.state.players[P1].skills == []
    assert table.state.players[P1].health == 4 and table.state.players[P2].health == 4
    assert table.state.hand(P1) == (retained.id,)
    assert table.state.hand(P2) == (target_first.id,)
    assert table.state.hand(P3) == ()
    assert _processing(table) == ()
    assert _discard(table) == (target_second.id, trick.id)
    assert _timings(table) == ["cards_moved", "cards_moved", "cards_moved"]
    assert not any(isinstance(record, InvocationRecord) for record in table.recorder.records)
    [(_observation, _request, view, selected)] = seen
    [decision] = _decisions(table)
    assert (decision.player, decision.context, decision.accepted) == (
        P1,
        DISMANTLE_REASON,
        True,
    )
    assert decision.view == view and decision.selected == selected
    assert decision.source_skill is None and decision.invocation_id is None


def test_snatch_chooses_hidden_card_and_appends_actual_gained_card_to_user_hand() -> None:
    deck = build_target_deck()
    trick = _one(deck, SNATCH)
    retained = _named(deck, WINE)[0]
    gained = _named(deck, PEACH)[0]
    left = _named(deck, EVADE)[0]
    seen: list[Observation] = []

    def answer(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        seen.append(observation)
        assert observation.observer == P1 and request.context.player == P1
        assert request.context.reason == SNATCH_REASON
        own = next(player for player in observation.players if player.id == P1)
        assert own.hand == (_visible(retained),)
        target_view = next(player for player in observation.players if player.id == P2)
        assert target_view.hand is None and target_view.hand_count == 2
        assert observation.processing == (_visible(trick),)
        return _pick_hidden(view, prompt=SNATCH_PROMPT, count=2, index=0)

    table = _table(answer)
    _give(table, P1, retained, trick)
    _give(table, P2, gained, left)
    table.enter_play(1, P1)

    result = drive(table.runtime, table.use_snatch(P1, trick.id, P2))

    assert result == BasicUseResult("gained", P1, trick.id, (P2,), target_hand_card=gained.id)
    assert result.damage is None and result.response_card is None
    assert result.recovery is None and result.drawn == ()
    assert result.nullifications == () and result.duel_slashes == ()
    assert table.state.hand(P1) == (retained.id, gained.id)
    assert table.state.hand(P2) == (left.id,)
    assert _discard(table) == (trick.id,) and _processing(table) == ()
    assert table.state.players[P1].health == 4 and table.state.players[P2].health == 4
    assert _timings(table) == ["cards_moved", "cards_moved", "cards_moved"]
    [decision] = _decisions(table)
    assert (decision.player, decision.context, decision.accepted) == (P1, SNATCH_REASON, True)
    assert not any(isinstance(record, InvocationRecord) for record in table.recorder.records)
    assert len(seen) == 1


def test_dismantle_allows_distance_two_while_snatch_requires_exactly_one() -> None:
    deck = build_target_deck()
    dismantle = _one(deck, DISMANTLE)
    snatch = _one(deck, SNATCH)
    p2_card = _named(deck, EVADE)[0]
    p4_card = _named(deck, EVADE)[1]
    p3_first, p3_second = _named(deck, PEACH)[:2]
    retained = _one(deck, DUEL)

    def answer(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        assert observation.observer == P1
        if request.context.reason == DISMANTLE_REASON:
            return _pick_hidden(view, prompt=DISMANTLE_PROMPT, count=2, index=1)
        assert request.context.reason == SNATCH_REASON
        return _pick_hidden(view, prompt=SNATCH_PROMPT, count=1, index=0)

    table = _table(answer, players=4)
    _give(table, P1, retained, dismantle, snatch)
    _give(table, P2, p2_card)
    _give(table, P3, p3_first, p3_second)
    _give(table, P4, p4_card)
    table.enter_play(1, P1)

    # In four living seats P1 to P3 is base distance two: legal for Dismantle.
    result = drive(table.runtime, table.use_dismantle(P1, dismantle.id, P3))
    assert result.status == "discarded" and result.target_hand_card == p3_second.id
    assert table.state.hand(P1) == (retained.id, snatch.id)
    assert table.state.hand(P2) == (p2_card.id,)
    assert table.state.hand(P3) == (p3_first.id,)
    assert table.state.hand(P4) == (p4_card.id,)
    assert _discard(table) == (p3_second.id, dismantle.id)

    # Snatch rejects P3 at distance two before committing or opening Wuxie.
    snapshot = table.state.snapshot()
    count = len(table.recorder.records)
    with pytest.raises(UseRejected, match="candidate distance 1 after mounts"):
        drive(table.runtime, table.use_snatch(P1, snatch.id, P3))
    assert table.state.snapshot() == snapshot and len(table.recorder.records) == count
    assert table.state.hand(P1) == (retained.id, snatch.id)
    assert table.state.hand(P3) == (p3_first.id,)
    assert _processing(table) == () and len(_decisions(table)) == 1

    # P4 is the other adjacent living seat at distance one, so the same
    # retained Snatch can resolve against P4 later in this play phase.
    gained = drive(table.runtime, table.use_snatch(P1, snatch.id, P4))
    assert gained.status == "gained" and gained.target_hand_card == p4_card.id
    assert table.state.hand(P1) == (retained.id, p4_card.id)
    assert table.state.hand(P2) == (p2_card.id,) and table.state.hand(P4) == ()
    assert _discard(table) == (p3_second.id, dismantle.id, snatch.id)
    assert [record.context for record in _decisions(table)] == [
        DISMANTLE_REASON,
        SNATCH_REASON,
    ]


def test_hand_tricks_reject_bad_actor_target_and_physical_card_without_change() -> None:
    deck = build_target_deck()
    dismantle, other_dismantle = _named(deck, DISMANTLE)[:2]
    snatch = _one(deck, SNATCH)
    wrong_faces = (
        _named(deck, EVADE)[0],
        _one(deck, FIRE_SLASH),
        _one(deck, THUNDER_SLASH),
        _one(deck, DUEL),
        _named(deck, PEACH)[0],
        _one(deck, WINE),
    )
    table = _table()
    _give(table, P1, dismantle, snatch, *wrong_faces)
    _give(table, P2, other_dismantle)

    _assert_rejected_without_change(
        table, table.use_dismantle(P1, dismantle.id, P2), "own entered play phase"
    )
    _assert_rejected_without_change(
        table, table.use_snatch(P1, snatch.id, P2), "own entered play phase"
    )
    table.enter_play(1, P1)
    for method in (table.use_dismantle, table.use_snatch):
        _assert_rejected_without_change(
            table, method(P1, other_dismantle.id, P2), "not in the user's hand"
        )
    _assert_rejected_without_change(
        table, table.use_dismantle(P1, snatch.id, P2), "requires a physical 过河拆桥"
    )
    _assert_rejected_without_change(
        table, table.use_snatch(P1, dismantle.id, P3), "requires a physical 顺手牵羊"
    )
    for wrong_face in wrong_faces:
        _assert_rejected_without_change(
            table, table.use_dismantle(P1, wrong_face.id, P2), "requires a physical 过河拆桥"
        )
        _assert_rejected_without_change(
            table, table.use_snatch(P1, wrong_face.id, P3), "requires a physical 顺手牵羊"
        )
    for trick, method, name in (
        (dismantle, table.use_dismantle, "过河拆桥"),
        (snatch, table.use_snatch, "顺手牵羊"),
    ):
        for target in (P1, PlayerId(99)):
            _assert_rejected_without_change(
                table,
                method(P1, trick.id, target),
                f"{name} target must be another living player",
            )
        # P3 is a living empty-handed target: in base range for Snatch, but
        # still not a legal target of either hand trick.
        _assert_rejected_without_change(table, method(P1, trick.id, P3), "must have a hand card")
        table.state.players[P3].alive = False
        _assert_rejected_without_change(table, method(P1, trick.id, P3), "another living player")
        table.state.players[P3].alive = True
    _assert_rejected_without_change(
        table, table.use_dismantle(P2, other_dismantle.id, P1), "own entered play phase"
    )
    assert table.state.hand(P1) == (dismantle.id, snatch.id, *(c.id for c in wrong_faces))
    assert table.state.hand(P2) == (other_dismantle.id,) and table.state.hand(P3) == ()
    assert _processing(table) == () and _discard(table) == ()
    assert _decisions(table) == [] and _timings(table) == []


@pytest.mark.parametrize("kind", ["dismantle", "snatch"])
def test_single_nullify_cancels_hand_trick_before_hidden_choice(kind: str) -> None:
    deck = build_target_deck()
    trick = _one(deck, DISMANTLE if kind == "dismantle" else SNATCH)
    target_name = DISMANTLE if kind == "dismantle" else SNATCH
    retained = _named(deck, PEACH)[0]
    kept_by_target = _named(deck, EVADE)[0]
    nullify = _named(deck, NULLIFY)[0]
    asked: list[PlayerId] = []

    def answer(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        assert request.context.reason == NULLIFY_REASON
        asked.append(observation.observer)
        assert observation.observer == P2
        return _pick_nullify(observation, view, target_name)

    table = _table(answer)
    _give(table, P1, retained, trick)
    _give(table, P2, nullify, kept_by_target)
    table.enter_play(1, P1)

    result = drive(
        table.runtime,
        table.use_dismantle(P1, trick.id, P2)
        if kind == "dismantle"
        else table.use_snatch(P1, trick.id, P2),
    )

    assert result == BasicUseResult(
        "nullified",
        P1,
        trick.id,
        (P2,),
        nullifications=(NullificationUse(P2, nullify.id, trick.id, effective=True),),
    )
    assert result.target_hand_card is None and result.damage is None and result.drawn == ()
    assert asked == [P2]
    assert table.state.hand(P1) == (retained.id,)
    assert table.state.hand(P2) == (kept_by_target.id,)
    assert _processing(table) == () and _discard(table) == (nullify.id, trick.id)
    assert _timings(table) == ["cards_moved"] * 4
    [decision] = _decisions(table)
    assert (decision.player, decision.context, decision.accepted) == (P2, NULLIFY_REASON, True)


@pytest.mark.parametrize("kind", ["dismantle", "snatch"])
def test_failed_nullification_can_empty_target_hand_before_resolved_no_card(kind: str) -> None:
    deck = build_target_deck()
    trick = _one(deck, DISMANTLE if kind == "dismantle" else SNATCH)
    target_name = DISMANTLE if kind == "dismantle" else SNATCH
    retained = _named(deck, PEACH)[0]
    first, second = _named(deck, NULLIFY)[:2]
    asked: list[PlayerId] = []

    def answer(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        # No hidden-hand choice is requested after the target's last hand card
        # was already spent as an ineffective Wuxie.
        assert request.context.reason == NULLIFY_REASON
        asked.append(observation.observer)
        if observation.observer == P2:
            return _pick_nullify(observation, view, target_name)
        assert observation.observer == P3
        return _pick_nullify(observation, view, NULLIFY)

    table = _table(answer)
    _give(table, P1, retained, trick)
    _give(table, P2, first)
    _give(table, P3, second)
    table.enter_play(1, P1)

    result = drive(
        table.runtime,
        table.use_dismantle(P1, trick.id, P2)
        if kind == "dismantle"
        else table.use_snatch(P1, trick.id, P2),
    )

    assert result == BasicUseResult(
        "no_card",
        P1,
        trick.id,
        (P2,),
        nullifications=(
            NullificationUse(P2, first.id, trick.id, effective=False),
            NullificationUse(P3, second.id, first.id, effective=True),
        ),
    )
    assert result.target_hand_card is None and result.damage is None and result.drawn == ()
    assert asked == [P2, P3]
    assert table.state.hand(P1) == (retained.id,)
    assert table.state.hand(P2) == () and table.state.hand(P3) == ()
    assert _processing(table) == ()
    # Innermost effective Wuxie settles first, then the ineffective one, then the trick.
    assert _discard(table) == (second.id, first.id, trick.id)
    assert _timings(table) == ["cards_moved"] * 6
    decisions = _decisions(table)
    assert [(record.player, record.context) for record in decisions] == [
        (P2, NULLIFY_REASON),
        (P3, NULLIFY_REASON),
    ]
    assert [record.selected for record in decisions] == [
        Selection("some", items=(pick(decision.view.children[0].options[0].handle),))
        for decision in decisions
    ]


def test_countered_wuxie_restores_dismantle_which_then_uses_remaining_hidden_card() -> None:
    deck = build_target_deck()
    trick = _one(deck, DISMANTLE)
    retained = _one(deck, DUEL)
    target_card = _named(deck, EVADE)[0]
    first, second = _named(deck, NULLIFY)[:2]
    order: list[tuple[PlayerId, str]] = []

    def answer(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        if request.context.reason == NULLIFY_REASON:
            order.append((observation.observer, NULLIFY_REASON))
            if observation.observer == P2:
                return _pick_nullify(observation, view, DISMANTLE)
            assert observation.observer == P3
            assert [card.name for card in observation.processing] == [DISMANTLE, NULLIFY]
            return _pick_nullify(observation, view, NULLIFY)
        assert request.context.reason == DISMANTLE_REASON
        order.append((observation.observer, DISMANTLE_REASON))
        assert observation.observer == P1
        own = next(player for player in observation.players if player.id == P1)
        assert own.hand == (_visible(retained),)
        target_view = next(player for player in observation.players if player.id == P2)
        assert target_view.hand is None and target_view.hand_count == 1
        # Both Wuxie cards already resolved to discard; only the trick remains public.
        assert observation.processing == (_visible(trick),)
        return _pick_hidden(view, prompt=DISMANTLE_PROMPT, count=1, index=0)

    table = _table(answer)
    _give(table, P1, retained, trick)
    _give(table, P2, first, target_card)
    _give(table, P3, second)
    table.enter_play(1, P1)

    result = drive(table.runtime, table.use_dismantle(P1, trick.id, P2))

    assert result.status == "discarded" and result.target_hand_card == target_card.id
    assert result.nullifications == (
        NullificationUse(P2, first.id, trick.id, effective=False),
        NullificationUse(P3, second.id, first.id, effective=True),
    )
    assert result.drawn == () and result.damage is None and result.duel_slashes == ()
    assert order == [(P2, NULLIFY_REASON), (P3, NULLIFY_REASON), (P1, DISMANTLE_REASON)]
    assert table.state.hand(P1) == (retained.id,)
    assert table.state.hand(P2) == () and table.state.hand(P3) == ()
    assert _discard(table) == (second.id, first.id, target_card.id, trick.id)
    assert _processing(table) == ()
    assert _timings(table) == ["cards_moved"] * 7
    decisions = _decisions(table)
    assert [(record.player, record.context, record.accepted) for record in decisions] == [
        (P2, NULLIFY_REASON, True),
        (P3, NULLIFY_REASON, True),
        (P1, DISMANTLE_REASON, True),
    ]


def test_forged_hidden_hand_choice_is_rejected_after_commit_without_moving_target_cards() -> None:
    deck = build_target_deck()
    trick = _one(deck, DISMANTLE)
    first, second = _named(deck, PEACH)[:2]
    table = _table(lambda *_args: Selection("option", handle="d1:forged"))
    _give(table, P1, trick)
    _give(table, P2, first, second)
    table.enter_play(1, P1)

    with pytest.raises(DecisionRejectedError):
        drive(table.runtime, table.use_dismantle(P1, trick.id, P2))

    assert table.state.hand(P1) == () and table.state.hand(P2) == (first.id, second.id)
    assert _processing(table) == (trick.id,) and _discard(table) == ()
    assert _timings(table) == ["cards_moved"]
    [decision] = _decisions(table)
    assert decision.player == P1 and decision.context == DISMANTLE_REASON
    assert decision.source_skill is None and decision.invocation_id is None
    assert not decision.accepted and decision.rejection_reason
    assert decision.selected == Selection("option", handle="d1:forged")
    count = len(table.recorder.records)
    with pytest.raises(UseRejected, match="no workflow for cards left in processing"):
        drive(table.runtime, table.use_dismantle(P1, trick.id, P2))
    assert len(table.recorder.records) == count
