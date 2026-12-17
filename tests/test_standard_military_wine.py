"""Target-deck Wine prototype behavior: candidate semantics, not formal coverage."""

from __future__ import annotations

from collections.abc import Awaitable
from typing import Any

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.rules.domain import (
    DamageNature,
    DamageOutcome,
    DyingOutcome,
    DyingRescue,
    RecoveryOutcome,
    describe,
)
from sgs.rules.standard_military import build_target_deck
from sgs.simulation.standard_military_basic_use import (
    EVADE,
    PEACH,
    SLASH,
    WINE,
    BasicUsePrototype,
    BasicUseResult,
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
    _processing,
    _table,
    _timings,
)


def _assert_rejected_without_change(
    table: BasicUsePrototype, request: Awaitable[Any], pattern: str
) -> None:
    before = table.state.snapshot()
    count = len(table.recorder.records)
    with pytest.raises(UseRejected, match=pattern):
        drive(table.runtime, request)
    assert table.state.snapshot() == before and len(table.recorder.records) == count


def test_wine_method1_arms_next_slash_once_per_turn_and_expires_across_turns() -> None:
    deck = build_target_deck()
    wines = _named(deck, WINE)
    first_wine, second_wine = wines[0], wines[1]
    slashes = _named(deck, SLASH)
    first, second, third = slashes[0], slashes[1], slashes[2]
    table = _table()
    _give(table, P1, first_wine, second_wine, first, second, third)
    table.enter_play(1, P1)

    armed = drive(table.runtime, table.use_wine(P1, first_wine.id))

    assert armed == BasicUseResult("wine_armed", P1, first_wine.id, (P1,))
    assert armed.damage is None and armed.response_card is None
    assert armed.recovery is None and armed.drawn == ()
    assert _discard(table) == (first_wine.id,) and _processing(table) == ()
    assert table.state.hand(P1) == (second_wine.id, first.id, second.id, third.id)
    assert _timings(table) == ["cards_moved"] and _decisions(table) == []

    before = table.state.snapshot()
    records = len(table.recorder.records)
    with pytest.raises(UseRejected, match="once per turn"):
        drive(table.runtime, table.use_wine(P1, second_wine.id))
    assert table.state.snapshot() == before and len(table.recorder.records) == records
    assert table.state.players[P2].health == 4

    boosted = drive(table.runtime, table.use_slash(P1, first.id, P2))
    assert boosted.status == "damaged" and boosted.damage is not None
    assert boosted.damage == DamageOutcome(
        requested=2,
        dealt=2,
        prevented=False,
        nature=DamageNature.NORMAL,
        hp_before=4,
        hp_after_application=2,
        hp_after_resolution=2,
        alive_after_resolution=True,
    )
    assert table.state.players[P2].health == 2

    # The old pending marker cannot boost a Slash in a later turn.
    table.enter_play(2, P1)
    later = drive(table.runtime, table.use_slash(P1, second.id, P2))
    assert later.status == "damaged" and later.damage is not None
    assert later.damage.requested == 1 and later.damage.dealt == 1
    assert table.state.players[P2].health == 1

    # The once-per-turn Wine use resets on a new turn, and its bonus follows
    # the user's next Slash even when that Slash targets a different seat.
    table.enter_play(3, P1)
    assert drive(table.runtime, table.use_wine(P1, second_wine.id)).status == "wine_armed"
    other_target = drive(table.runtime, table.use_slash(P1, third.id, P3))
    assert other_target.status == "damaged" and other_target.damage is not None
    assert other_target.damage.requested == 2 and other_target.damage.dealt == 2
    assert table.state.players[P3].health == 2 and table.state.players[P2].health == 1
    assert _discard(table) == (first_wine.id, first.id, second.id, second_wine.id, third.id)
    assert _decisions(table) == []


def test_armed_wine_is_consumed_when_its_next_slash_is_evaded() -> None:
    deck = build_target_deck()
    wine = _named(deck, WINE)[0]
    slashes = _named(deck, SLASH)
    first, second = slashes[0], slashes[1]
    evades = _named(deck, EVADE)
    first_evade, second_evade = evades[0], evades[1]
    views: list[ChoiceView] = []

    def evade_once_then_decline(
        _observation: Observation, _request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        views.append(view)
        if len(views) == 1:
            return Selection("some", items=(pick(view.children[0].options[0].handle),))
        return Selection("none")

    table = _table(evade_once_then_decline)
    _give(table, P1, wine, first, second)
    _give(table, P2, first_evade, second_evade)
    table.enter_play(1, P1)
    assert drive(table.runtime, table.use_wine(P1, wine.id)).status == "wine_armed"

    evaded = drive(table.runtime, table.use_slash(P1, first.id, P2))
    assert evaded.status == "evaded" and evaded.response_card == first_evade.id
    assert evaded.damage is None and table.state.players[P2].health == 4
    assert table.state.hand(P2) == (second_evade.id,)

    # A later unboosted Slash is declined by the target and deals only 1.
    table.enter_play(2, P1)
    declined = drive(table.runtime, table.use_slash(P1, second.id, P2))
    assert declined.status == "damaged" and declined.damage is not None
    assert declined.damage.requested == 1 and declined.damage.dealt == 1
    assert table.state.players[P2].health == 3
    assert table.state.hand(P2) == (second_evade.id,)
    assert len(views) == 2
    assert _discard(table) == (wine.id, first_evade.id, first.id, second.id)
    assert len(_decisions(table)) == 2 and all(record.accepted for record in _decisions(table))


def test_dying_self_can_use_wine_method2_and_negative_health_needs_both_rescues() -> None:
    deck = build_target_deck()
    attack_wine = _named(deck, WINE)[0]
    self_wine = _named(deck, WINE)[1]
    bystander_wine = _named(deck, WINE)[2]
    slash = _named(deck, SLASH)[0]
    peach = _named(deck, PEACH)[0]
    seen: list[tuple[PlayerId, list[str], Selection]] = []

    def rescue_self_with_first_available(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert request.context.reason == "standard_military.prototype/dying_rescue"
        assert view.kind == "optional" and view.children[0].kind == "options"
        labels = [option.label for option in view.children[0].options]
        selected = Selection("some", items=(pick(view.children[0].options[0].handle),))
        seen.append((observation.observer, labels, selected))
        return selected

    table = _table(rescue_self_with_first_available)
    _give(table, P1, attack_wine, slash)
    _give(table, P2, self_wine, peach)
    _give(table, P3, bystander_wine)
    table.runtime.change_health(P2, -3, reason="test setup: target at one health")
    table.enter_play(1, P1)

    assert drive(table.runtime, table.use_wine(P1, attack_wine.id)).status == "wine_armed"
    result = drive(table.runtime, table.use_slash(P1, slash.id, P2))

    expected_dying = DyingOutcome(
        target=P2,
        source=P1,
        entered_at_health=-1,
        rescues=(
            DyingRescue(P2, self_wine.id, RecoveryOutcome(P2, 1, -1, 0, 1)),
            DyingRescue(P2, peach.id, RecoveryOutcome(P2, 1, 0, 1, 1)),
        ),
        died=False,
        health_after=1,
    )
    assert result == BasicUseResult(
        "damaged",
        P1,
        slash.id,
        (P2,),
        damage=DamageOutcome(
            requested=2,
            dealt=2,
            prevented=False,
            nature=DamageNature.NORMAL,
            hp_before=1,
            hp_after_application=-1,
            hp_after_resolution=1,
            alive_after_resolution=True,
            dying=expected_dying,
        ),
    )
    assert [observer for observer, _labels, _selected in seen] == [P2, P2]
    assert seen[0][1] == [f"使用{describe(self_wine)}", f"使用{describe(peach)}"]
    assert seen[1][1] == [f"使用{describe(peach)}"]
    # P3 holds physical Wine, but Wine method 2 is only for the dying self.
    assert table.state.hand(P3) == (bystander_wine.id,)
    assert table.state.hand(P2) == () and table.state.players[P2].alive
    assert table.state.players[P2].health == 1
    assert _discard(table) == (attack_wine.id, self_wine.id, peach.id, slash.id)
    assert len(_decisions(table)) == 2
    assert all(record.accepted and record.player == P2 for record in _decisions(table))


def test_wine_method2_cannot_be_used_to_rescue_another_dying_player() -> None:
    deck = build_target_deck()
    slash = _named(deck, SLASH)[0]
    bystander_wine = _named(deck, WINE)[0]
    table = _table()  # Unexpected policy would raise: P3 must not even be asked.
    _give(table, P1, slash)
    _give(table, P3, bystander_wine)
    table.runtime.change_health(P2, -3, reason="test setup: target at one health")
    table.enter_play(1, P1)

    result = drive(table.runtime, table.use_slash(P1, slash.id, P2))

    assert result.status == "damaged" and result.damage is not None
    assert result.damage.dying == DyingOutcome(P2, P1, 0, (), True, 0)
    assert not table.state.players[P2].alive and table.state.players[P2].health == 0
    assert table.state.hand(P3) == (bystander_wine.id,) and table.state.hand(P2) == ()
    assert _decisions(table) == [] and _discard(table) == (slash.id,)


def test_wine_method1_rejects_wrong_phase_card_owner_and_dying_user_without_mutation() -> None:
    deck = build_target_deck()
    wines = _named(deck, WINE)
    first_wine, second_wine = wines[0], wines[1]
    peach = _named(deck, PEACH)[0]
    table = _table()
    _give(table, P1, first_wine, peach)
    _give(table, P2, second_wine)

    _assert_rejected_without_change(
        table, table.use_wine(P1, first_wine.id), "own entered play phase"
    )
    table.enter_play(1, P1)
    _assert_rejected_without_change(
        table, table.use_wine(P2, second_wine.id), "own entered play phase"
    )
    _assert_rejected_without_change(
        table, table.use_wine(P1, second_wine.id), "not in the user's hand"
    )
    _assert_rejected_without_change(table, table.use_wine(P1, peach.id), "requires a physical 酒")
    table.runtime.change_health(P1, -4, reason="test setup: zero health without entering dying")
    assert table.state.players[P1].alive and table.state.players[P1].health == 0
    _assert_rejected_without_change(
        table, table.use_wine(P1, first_wine.id), "Wine method 1 needs a living user not in dying"
    )
    assert table.state.hand(P1) == (first_wine.id, peach.id)
    assert _decisions(table) == [] and _timings(table) == [] and _processing(table) == ()
