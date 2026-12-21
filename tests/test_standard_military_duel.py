"""Candidate 决斗 settlement on the target-deck prototype, not formal coverage."""

from __future__ import annotations

from collections.abc import Awaitable
from typing import Any

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation, VisibleCard
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord
from sgs.engine.errors import DecisionRejectedError
from sgs.engine.state import Card
from sgs.rules.domain import DamageNature, DamageOutcome, DyingOutcome, describe
from sgs.rules.standard_military import build_target_deck
from sgs.simulation.standard_military_basic_use import (
    DUEL,
    FIRE_SLASH,
    NULLIFY,
    PEACH,
    PROTOTYPE_RULES_VERSION,
    SLASH,
    THUNDER_SLASH,
    BasicUsePrototype,
    BasicUseResult,
    DuelSlash,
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

DUEL_REASON = "standard_military.prototype/duel_slash"
DUEL_PROMPT = "是否打出一张【杀】响应【决斗】？"
SLASH_OPTIONS_PROMPT = "请选择要打出的【杀】"


def _play(view: ChoiceView, card: Card, offered: tuple[Card, ...]) -> Selection:
    """Pick one actual offered Slash card and verify the public labels shape."""

    assert view.kind == "optional" and view.prompt == DUEL_PROMPT
    [inner] = view.children
    assert inner.kind == "options" and inner.prompt == SLASH_OPTIONS_PROMPT
    assert [option.label for option in inner.options] == [
        f"打出{describe(candidate)}" for candidate in offered
    ]
    handles = [option.handle for option in inner.options]
    assert len(set(handles)) == len(offered)
    assert not set(handles) & {str(candidate.id) for candidate in offered}
    # Distinct physical prints can share the same public suit/rank label. The
    # per-decision handles still address each offered card unambiguously.
    index = offered.index(card)
    return Selection("some", items=(pick(inner.options[index].handle),))


def _damage_before(table: BasicUsePrototype) -> EventRecord:
    records = [
        record
        for record in table.recorder.records
        if isinstance(record, EventRecord) and record.timing == "damage.before"
    ]
    assert len(records) == 1
    return records[0]


def _assert_rejected_without_change(
    table: BasicUsePrototype, request: Awaitable[Any], pattern: str
) -> None:
    before = table.state.snapshot()
    count = len(table.recorder.records)
    with pytest.raises(UseRejected, match=pattern):
        drive(table.runtime, request)
    assert table.state.snapshot() == before and len(table.recorder.records) == count


def test_duel_target_without_slash_takes_one_normal_damage_from_user() -> None:
    deck = build_target_deck()
    duel = _one(deck, DUEL)
    peach = _named(deck, PEACH)[0]
    table = _table()
    _give(table, P1, duel)
    _give(table, P2, peach)
    table.enter_play(1, P1)

    result = drive(table.runtime, table.use_duel(P1, duel.id, P2))

    assert result == BasicUseResult(
        "damaged",
        P1,
        duel.id,
        (P2,),
        damage=DamageOutcome(
            requested=1,
            dealt=1,
            prevented=False,
            nature=DamageNature.NORMAL,
            hp_before=4,
            hp_after_application=3,
            hp_after_resolution=3,
            alive_after_resolution=True,
            hp_reduced=1,
        ),
        duel_slashes=(),
    )
    assert result.nullifications == () and result.response_card is None
    assert result.recovery is None and result.drawn == ()
    assert table.state.players[P1].health == 4 and table.state.players[P2].health == 3
    assert table.state.hand(P1) == () and table.state.hand(P2) == (peach.id,)
    assert _processing(table) == () and _discard(table) == (duel.id,)
    assert table.runtime.rules_version == PROTOTYPE_RULES_VERSION
    assert table.rules.skills == {} and table.state.players[P1].skills == []
    assert _timings(table) == [
        "cards_moved",
        "health.changed",
        "damage.after",
        "damage.before",
        "cards_moved",
    ]
    assert _decisions(table) == []
    assert not any(isinstance(record, InvocationRecord) for record in table.recorder.records)
    event = _damage_before(table)
    assert event.actor == P1 and event.targets == (P2,) and event.source_card == duel.id
    assert event.payload["source"] == int(P1) and event.payload["target"] == int(P2)
    assert event.payload["amount"] == 1 and event.payload["nature"] == "normal"
    assert event.payload["card"] == int(duel.id)


def test_duel_alternates_all_three_slash_faces_and_failure_damages_that_player() -> None:
    deck = build_target_deck()
    duel = _one(deck, DUEL)
    normal = _named(deck, SLASH)[0]
    fire = _one(deck, FIRE_SLASH)
    thunder = _one(deck, THUNDER_SLASH)
    observations: list[Observation] = []

    def answer(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        assert request.context.reason == DUEL_REASON
        observations.append(observation)
        if observation.observer == P2:
            assert observation.processing == (
                VisibleCard(duel.id, duel.name, duel.suit, duel.rank, kind=duel.kind),
            )
            own = next(player for player in observation.players if player.id == P2)
            if len(observations) == 1:
                assert own.hand == tuple(
                    VisibleCard(card.id, card.name, card.suit, card.rank, kind=card.kind)
                    for card in (fire, normal)
                )
                assert (
                    observation.players[0].hand is None and observation.players[0].hand_count == 1
                )
                return _play(view, fire, (fire, normal))
            assert own.hand == tuple(
                VisibleCard(card.id, card.name, card.suit, card.rank, kind=card.kind)
                for card in (normal,)
            )
            return _play(view, normal, (normal,))
        assert observation.observer == P1
        own = next(player for player in observation.players if player.id == P1)
        assert own.hand == tuple(
            VisibleCard(card.id, card.name, card.suit, card.rank, kind=card.kind)
            for card in (thunder,)
        )
        assert next(player for player in observation.players if player.id == P2).hand is None
        return _play(view, thunder, (thunder,))

    table = _table(answer)
    _give(table, P1, duel, thunder)
    _give(table, P2, fire, normal)
    table.enter_play(1, P1)

    result = drive(table.runtime, table.use_duel(P1, duel.id, P2))

    assert result.status == "damaged" and result.targets == (P2,)
    assert result.damage == DamageOutcome(
        requested=1,
        dealt=1,
        prevented=False,
        nature=DamageNature.NORMAL,
        hp_before=4,
        hp_after_application=3,
        hp_after_resolution=3,
        alive_after_resolution=True,
        hp_reduced=1,
    )
    # The target started, the user answered thunder, the target answered
    # normal, then the user had no Slash. The user is the one damaged.
    assert result.duel_slashes == (
        DuelSlash(P2, fire.id),
        DuelSlash(P1, thunder.id),
        DuelSlash(P2, normal.id),
    )
    assert result.nullifications == () and result.response_card is None
    assert table.state.players[P1].health == 3 and table.state.players[P2].health == 4
    assert table.state.hand(P1) == () and table.state.hand(P2) == ()
    assert _processing(table) == () and _discard(table) == (fire.id, thunder.id, normal.id, duel.id)
    # No fourth decision is fabricated for the player with no Slash.
    assert len(observations) == 3
    assert _timings(table) == [
        "cards_moved",
        "cards_moved",
        "cards_moved",
        "cards_moved",
        "health.changed",
        "damage.after",
        "damage.before",
        "cards_moved",
    ]
    decisions = _decisions(table)
    assert [(record.player, record.context, record.accepted) for record in decisions] == [
        (P2, DUEL_REASON, True),
        (P1, DUEL_REASON, True),
        (P2, DUEL_REASON, True),
    ]
    assert all(record.source_skill is None and record.invocation_id is None for record in decisions)
    event = _damage_before(table)
    assert event.actor == P2 and event.targets == (P1,) and event.source_card == duel.id
    assert event.payload["source"] == int(P2) and event.payload["target"] == int(P1)
    assert event.payload["amount"] == 1 and event.payload["nature"] == "normal"


def test_user_may_decline_duel_slash_keeps_it_and_takes_damage_from_target() -> None:
    deck = build_target_deck()
    duel = _one(deck, DUEL)
    retained = _named(deck, SLASH)[0]
    fire = _one(deck, FIRE_SLASH)
    asked: list[tuple[PlayerId, Selection | None]] = []

    def answer(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        assert request.context.reason == DUEL_REASON
        if observation.observer == P2:
            selected = _play(view, fire, (fire,))
            asked.append((P2, selected))
            return selected
        assert observation.observer == P1
        assert _play(view, retained, (retained,)).kind == "some"
        asked.append((P1, None))
        return Selection("none")

    table = _table(answer)
    _give(table, P1, duel, retained)
    _give(table, P2, fire)
    table.enter_play(1, P1)

    result = drive(table.runtime, table.use_duel(P1, duel.id, P2))

    assert result.status == "damaged" and result.damage is not None
    assert result.damage.dealt == 1 and result.damage.hp_after_resolution == 3
    assert result.duel_slashes == (DuelSlash(P2, fire.id),)
    assert [player for player, _ in asked] == [P2, P1] and asked[1][1] is None
    assert table.state.players[P1].health == 3 and table.state.players[P2].health == 4
    assert table.state.hand(P1) == (retained.id,) and table.state.hand(P2) == ()
    assert _discard(table) == (fire.id, duel.id) and _processing(table) == ()
    decisions = _decisions(table)
    assert decisions[0].selected == asked[0][1]
    assert decisions[1].selected == Selection("none") and decisions[1].accepted

    # Declining during the Duel did not consume the retained card's ordinary
    # play-phase Slash use.
    later = drive(table.runtime, table.use_slash(P1, retained.id, P2))
    assert later.status == "damaged" and later.damage is not None and later.damage.dealt == 1
    assert table.state.players[P2].health == 3 and table.state.hand(P1) == ()
    assert _discard(table) == (fire.id, duel.id, retained.id)


def test_nullify_cancels_duel_before_any_slash_request_or_damage() -> None:
    deck = build_target_deck()
    duel = _one(deck, DUEL)
    retained = _named(deck, SLASH)[0]
    fire = _one(deck, FIRE_SLASH)
    nullify = _named(deck, NULLIFY)[0]
    asked: list[PlayerId] = []

    def answer(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        assert request.context.reason == "standard_military.prototype/nullify"
        asked.append(observation.observer)
        assert observation.observer == P2
        assert view.kind == "optional"
        assert view.prompt == "是否使用一张【无懈可击】抵消【决斗】？"
        [inner] = view.children
        assert inner.kind == "options"
        assert [option.label for option in inner.options] == [f"使用{describe(nullify)}"]
        # The would-be Duel target still holds a real Slash, which must not be offered.
        own = next(player for player in observation.players if player.id == P2)
        assert own.hand is not None and [card.id for card in own.hand] == [nullify.id, fire.id]
        return Selection("some", items=(pick(inner.options[0].handle),))

    table = _table(answer)
    _give(table, P1, duel, retained)
    _give(table, P2, nullify, fire)
    table.enter_play(1, P1)

    result = drive(table.runtime, table.use_duel(P1, duel.id, P2))

    assert result == BasicUseResult(
        "nullified",
        P1,
        duel.id,
        (P2,),
        nullifications=(NullificationUse(P2, nullify.id, duel.id, effective=True),),
    )
    assert result.damage is None and result.duel_slashes == () and result.drawn == ()
    assert asked == [P2]
    assert table.state.players[P1].health == 4 and table.state.players[P2].health == 4
    assert table.state.hand(P1) == (retained.id,) and table.state.hand(P2) == (fire.id,)
    assert _processing(table) == () and _discard(table) == (nullify.id, duel.id)
    assert _timings(table) == ["cards_moved"] * 4
    [decision] = _decisions(table)
    assert decision.player == P2
    assert decision.context == "standard_military.prototype/nullify"
    assert "damage.before" not in _timings(table) and "damage.after" not in _timings(table)


def test_forged_duel_slash_response_is_rejected_after_commit_without_damage() -> None:
    deck = build_target_deck()
    duel = _one(deck, DUEL)
    fire = _one(deck, FIRE_SLASH)
    table = _table(
        lambda *_args: Selection("some", items=(Selection("option", handle="d1:forged"),))
    )
    _give(table, P1, duel)
    _give(table, P2, fire)
    table.enter_play(1, P1)

    with pytest.raises(DecisionRejectedError):
        drive(table.runtime, table.use_duel(P1, duel.id, P2))

    assert table.state.players[P1].health == 4 and table.state.players[P2].health == 4
    assert table.state.hand(P1) == () and table.state.hand(P2) == (fire.id,)
    assert _processing(table) == (duel.id,) and _discard(table) == ()
    assert _timings(table) == ["cards_moved"]
    [decision] = _decisions(table)
    assert isinstance(decision, DecisionRecord)
    assert decision.player == P2 and decision.context == DUEL_REASON
    assert not decision.accepted and decision.rejection_reason
    assert decision.selected == Selection("some", items=(Selection("option", handle="d1:forged"),))
    # Duel use was committed; a rejected response neither resumes nor fabricates
    # damage, and the unresolved processing card closes further prototype actions.
    count = len(table.recorder.records)
    with pytest.raises(UseRejected, match="no workflow for cards left in processing"):
        drive(table.runtime, table.use_duel(P1, duel.id, P2))
    assert len(table.recorder.records) == count


def test_slashes_played_in_duel_are_not_uses_or_wine_consumption_or_duel_bonus() -> None:
    deck = build_target_deck()
    wine = _named(deck, "酒")[0]
    duel = _one(deck, DUEL)
    first, second = _named(deck, SLASH)[:2]
    fire = _one(deck, FIRE_SLASH)

    def answer(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        assert request.context.reason == DUEL_REASON
        if observation.observer == P2:
            return _play(view, fire, (fire,))
        assert observation.observer == P1
        # Both normal Slashes are genuine response candidates; choose the first.
        assert view.kind == "optional"
        [inner] = view.children
        assert [option.label for option in inner.options] == [
            f"打出{describe(first)}",
            f"打出{describe(second)}",
        ]
        return _play(view, first, (first, second))

    table = _table(answer)
    _give(table, P1, wine, duel, first, second)
    _give(table, P2, fire)
    table.enter_play(1, P1)

    armed = drive(table.runtime, table.use_wine(P1, wine.id))
    assert armed.status == "wine_armed"
    result = drive(table.runtime, table.use_duel(P1, duel.id, P2))

    assert result.status == "damaged" and result.damage is not None
    # Wine boosts the next Slash *used*, not Duel damage caused after a Slash was played.
    assert result.damage.requested == 1 and result.damage.dealt == 1
    assert result.damage.hp_after_resolution == 3
    assert result.duel_slashes == (DuelSlash(P2, fire.id), DuelSlash(P1, first.id))
    assert result.nullifications == ()
    assert table.state.players[P2].health == 3 and table.state.players[P1].health == 4
    assert table.state.hand(P2) == () and table.state.hand(P1) == (second.id,)
    assert _discard(table) == (wine.id, fire.id, first.id, duel.id)

    # Playing first as a Duel response neither spent this phase's Slash use nor
    # consumed the still-armed Wine; the next actual Slash use gets both.
    used = drive(table.runtime, table.use_slash(P1, second.id, P2))
    assert used.status == "damaged" and used.damage is not None
    assert used.damage.requested == 2 and used.damage.dealt == 2
    assert used.damage.hp_before == 3 and used.damage.hp_after_resolution == 1
    assert used.duel_slashes == () and used.nullifications == ()
    assert table.state.players[P2].health == 1 and table.state.hand(P1) == ()
    assert _discard(table) == (wine.id, fire.id, first.id, duel.id, second.id)
    assert [record.context for record in _decisions(table)] == [DUEL_REASON, DUEL_REASON]


def test_duel_has_no_base_range_limit_and_validates_request_before_commit() -> None:
    deck = build_target_deck()
    duel, other_duel = _named(deck, DUEL)[:2]
    normal = _named(deck, SLASH)[0]
    fire = _one(deck, FIRE_SLASH)
    thunder = _one(deck, THUNDER_SLASH)
    peach = _named(deck, PEACH)[0]
    # Four living seats: P1 to P3 has base distance two, allowed for Duel.
    table = _table(players=4)
    _give(table, P1, duel, normal, fire, thunder, peach)
    _give(table, P2, other_duel)

    _assert_rejected_without_change(
        table, table.use_duel(P1, duel.id, P3), "own entered play phase"
    )
    table.enter_play(1, P1)
    _assert_rejected_without_change(
        table, table.use_duel(P1, other_duel.id, P3), "not in the user's hand"
    )
    for wrong_face in (normal, fire, thunder, peach):
        _assert_rejected_without_change(
            table, table.use_duel(P1, wrong_face.id, P3), "requires a physical 决斗"
        )
    _assert_rejected_without_change(table, table.use_duel(P1, duel.id, P1), "another living player")
    _assert_rejected_without_change(
        table, table.use_duel(P1, duel.id, PlayerId(99)), "another living player"
    )
    table.state.players[P4].alive = False
    _assert_rejected_without_change(table, table.use_duel(P1, duel.id, P4), "another living player")
    assert table.state.hand(P1) == (duel.id, normal.id, fire.id, thunder.id, peach.id)
    assert _decisions(table) == [] and _timings(table) == []

    # Restore the fixture-only living flag so the valid distance-two use can run.
    table.state.players[P4].alive = True
    result = drive(table.runtime, table.use_duel(P1, duel.id, P3))
    assert result.status == "damaged" and result.damage is not None
    assert result.damage.dealt == 1 and result.duel_slashes == ()
    assert table.state.players[P3].health == 3 and table.state.players[P1].health == 4
    assert table.state.hand(P3) == () and _discard(table) == (duel.id,)


def test_lethal_duel_damage_uses_injected_dying_profile_and_still_discards_duel() -> None:
    deck = build_target_deck()
    duel = _one(deck, DUEL)
    evade = _named(deck, "闪")[0]
    table = _table()
    _give(table, P1, duel)
    _give(table, P2, evade)
    table.runtime.change_health(P2, -3, reason="test setup: Duel target at one health")
    table.enter_play(1, P1)

    result = drive(table.runtime, table.use_duel(P1, duel.id, P2))

    assert result.status == "damaged" and result.duel_slashes == () and result.nullifications == ()
    assert result.damage == DamageOutcome(
        requested=1,
        dealt=1,
        prevented=False,
        nature=DamageNature.NORMAL,
        hp_before=1,
        hp_after_application=0,
        hp_after_resolution=0,
        alive_after_resolution=False,
        hp_reduced=1,
        dying=DyingOutcome(
            target=P2,
            source=P1,
            entered_at_health=0,
            rescues=(),
            died=True,
            health_after=0,
        ),
    )
    assert table.state.players[P2].alive is False and table.state.players[P2].health == 0
    assert table.state.players[P1].health == 4
    assert table.state.hand(P1) == () and table.state.hand(P2) == ()
    assert _processing(table) == ()
    # Non-rescue death discards the target's hand; the already-used Duel then
    # also goes to discard even though its target died from the damage.
    assert _discard(table) == (evade.id, duel.id)
    timings = _timings(table)
    assert timings.count("dying.enter") == 1 and timings.count("death") == 1
    assert timings[-1] == "cards_moved"
    assert _decisions(table) == []
    event = _damage_before(table)
    assert event.actor == P1 and event.targets == (P2,) and event.source_card == duel.id
    assert event.payload["card"] == int(duel.id)
