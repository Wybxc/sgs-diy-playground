"""Single-target effects revalidate living participants after nullification."""

from __future__ import annotations

from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.standard_military.basic import EVADE
from sgs.rules.standard_military.delayed import INDULGENCE, DelayedTrickUseStatus
from sgs.rules.standard_military.tricks import (
    DISMANTLE,
    DUEL,
    FIRE_ATTACK,
    INSIGHT,
    NULLIFY,
    SNATCH,
    TrickCardRules,
    TrickUseOutcome,
    TrickUseStatus,
)
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_rule_multi_target_death import KillTargetOnEvent
from tests.test_standard_military_borrow_sword import BorrowResponder
from tests.test_standard_military_delayed_tricks import _enter_judge
from tests.test_standard_military_tricks import _responder_runtime, _runtime

P1, P2, P4, P5 = (PlayerId(index) for index in (1, 2, 4, 5))


def _counter_nullify_runtime(
    hands: dict[int, tuple[str, ...]],
    *,
    victim: PlayerId = P2,
) -> tuple[
    GameRuntime,
    TrickCardRules,
    MemoryRecorder,
    dict[int, list[CardId]],
    BorrowResponder,
    CardId,
    CardId,
]:
    holder: list[BorrowResponder] = []
    policy = ScriptedPolicy(lambda *args: holder[0](*args))
    runtime, rules, recorder, ids = _runtime(
        hands,
        policy=policy,
        seats=(1, 2, 3, 4, 5),
    )
    responder = BorrowResponder(runtime.state)
    holder.append(responder)
    first_nullify, counter_nullify = ids[4][0], ids[5][0]
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "card_committed" and event.source_card == first_nullify,
        victim,
    )
    responder.nullify_script.extend(((P4, first_nullify), (P5, counter_nullify)))
    enter_play(runtime, 1, 1)
    return runtime, rules, recorder, ids, responder, first_nullify, counter_nullify


def test_duel_does_not_damage_target_killed_during_nested_nullification() -> None:
    runtime, rules, _recorder, ids, responder, first_nullify, counter_nullify = (
        _counter_nullify_runtime({1: (DUEL,), 2: (), 4: (NULLIFY,), 5: (NULLIFY,)})
    )
    state = runtime.state
    duel = ids[1][0]

    outcome = drive(runtime, rules.use_duel(P1, duel, P2))

    assert isinstance(outcome, TrickUseOutcome)
    assert outcome.status is TrickUseStatus.UNAVAILABLE
    assert outcome.damage is None and outcome.duel_slashes == ()
    assert [(item.user, item.effective) for item in outcome.nullifications] == [
        (P4, False),
        (P5, True),
    ]
    assert not state.players[P2].alive
    assert state.players[P1].alive and state.players[P5].alive
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        counter_nullify,
        first_nullify,
        duel,
    )
    assert [reason for _, reason in responder.asked] == [
        "standard_military.tricks/nullify",
        "standard_military.tricks/nullify",
    ]
    assert state.invariant_violations() == []


def test_fire_attack_reports_unavailable_when_target_dies_during_nullification() -> None:
    runtime, rules, _recorder, ids, responder, first_nullify, counter_nullify = (
        _counter_nullify_runtime({1: (FIRE_ATTACK,), 2: (EVADE,), 4: (NULLIFY,), 5: (NULLIFY,)})
    )
    state = runtime.state
    fire_attack = ids[1][0]
    target_card = ids[2][0]

    outcome = drive(runtime, rules.use_fire_attack(P1, fire_attack, P2))

    assert outcome.status is TrickUseStatus.UNAVAILABLE
    assert outcome.revealed is None and outcome.discarded is None and outcome.damage is None
    assert not state.players[P2].alive
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        target_card,
        counter_nullify,
        first_nullify,
        fire_attack,
    )
    assert [reason for _, reason in responder.asked] == [
        "standard_military.tricks/nullify",
        "standard_military.tricks/nullify",
    ]
    assert state.invariant_violations() == []


def test_area_trick_reports_unavailable_when_target_dies_during_nullification() -> None:
    runtime, rules, _recorder, ids, _responder, first_nullify, counter_nullify = (
        _counter_nullify_runtime({1: (DISMANTLE,), 2: (EVADE,), 4: (NULLIFY,), 5: (NULLIFY,)})
    )
    state = runtime.state
    dismantle = ids[1][0]
    target_card = ids[2][0]

    outcome = drive(runtime, rules.use_dismantle(P1, dismantle, P2))

    assert outcome.status is TrickUseStatus.UNAVAILABLE
    assert outcome.chosen is None and outcome.chosen_area is None
    assert not state.players[P2].alive
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        target_card,
        counter_nullify,
        first_nullify,
        dismantle,
    )
    assert state.invariant_violations() == []


def test_dismantle_reports_unavailable_when_user_dies_during_nested_nullification() -> None:
    runtime, rules, _recorder, ids, responder, first_nullify, counter_nullify = (
        _counter_nullify_runtime(
            {1: (DISMANTLE,), 2: (EVADE,), 4: (NULLIFY,), 5: (NULLIFY,)},
            victim=P1,
        )
    )
    state = runtime.state
    dismantle = ids[1][0]
    target_card = ids[2][0]

    outcome = drive(runtime, rules.use_dismantle(P1, dismantle, P2))

    assert outcome.status is TrickUseStatus.UNAVAILABLE
    assert outcome.chosen is None and outcome.chosen_area is None
    assert not state.players[P1].alive
    assert state.hand(P2) == (target_card,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        counter_nullify,
        first_nullify,
        dismantle,
    )
    assert [reason for _, reason in responder.asked] == [
        "standard_military.tricks/nullify",
        "standard_military.tricks/nullify",
    ]
    assert state.invariant_violations() == []


def test_snatch_reports_unavailable_when_user_dies_during_nested_nullification() -> None:
    runtime, rules, _recorder, ids, responder, first_nullify, counter_nullify = (
        _counter_nullify_runtime(
            {1: (SNATCH,), 2: (EVADE,), 4: (NULLIFY,), 5: (NULLIFY,)},
            victim=P1,
        )
    )
    state = runtime.state
    snatch = ids[1][0]
    target_card = ids[2][0]

    outcome = drive(runtime, rules.use_snatch(P1, snatch, P2))

    assert outcome.status is TrickUseStatus.UNAVAILABLE
    assert outcome.chosen is None and outcome.chosen_area is None
    assert not state.players[P1].alive
    assert state.hand(P2) == (target_card,)
    assert state.hand(P1) == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        counter_nullify,
        first_nullify,
        snatch,
    )
    assert [reason for _, reason in responder.asked] == [
        "standard_military.tricks/nullify",
        "standard_military.tricks/nullify",
    ]
    assert state.invariant_violations() == []


def test_delayed_trick_stops_when_target_dies_during_judge_counter_nullification() -> None:
    runtime, rules, _recorder, ids, _responder, first_nullify, counter_nullify = (
        _counter_nullify_runtime({1: (INDULGENCE,), 4: (NULLIFY,), 5: (NULLIFY,)})
    )
    state = runtime.state
    indulgence = ids[1][0]

    outcome = drive(runtime, rules.use_indulgence(P1, indulgence, P2))

    assert outcome.status is DelayedTrickUseStatus.PLACED
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P2)) == (indulgence,)
    assert state.players[P2].alive and not outcome.nullifications
    deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    scheduler, phases = _enter_judge(
        runtime, P2, order=(P2, *[who for who in state.players if who != P2])
    )
    [delayed] = drive(runtime, phases.resolve_judge_phase(P2)).resolutions
    assert [(item.user, item.effective) for item in delayed.nullifications] == [
        (P4, False),
        (P5, True),
    ]
    assert delayed.judgment is None and scheduler.skipped == []
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == deck
    assert indulgence not in state.judge_placements
    assert not state.players[P2].alive
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P2)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        counter_nullify,
        first_nullify,
        indulgence,
    )
    assert state.invariant_violations() == []


def test_insight_does_not_draw_for_user_killed_during_nested_nullification() -> None:
    runtime, rules, _recorder, ids, responder, first_nullify, counter_nullify = (
        _counter_nullify_runtime(
            {1: (INSIGHT,), 4: (NULLIFY,), 5: (NULLIFY,)},
            victim=P1,
        )
    )
    state = runtime.state
    insight = ids[1][0]
    deck_before = state.cards_in(ZoneRef(ZoneKind.DECK))

    outcome = drive(runtime, rules.use_insight(P1, insight))

    assert outcome.status is TrickUseStatus.UNAVAILABLE
    assert outcome.drawn == ()
    assert [(item.user, item.effective) for item in outcome.nullifications] == [
        (P4, False),
        (P5, True),
    ]
    assert not state.players[P1].alive
    assert state.players[P5].alive
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == deck_before
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        counter_nullify,
        first_nullify,
        insight,
    )
    assert [reason for _, reason in responder.asked] == [
        "standard_military.tricks/nullify",
        "standard_military.tricks/nullify",
    ]
    assert state.invariant_violations() == []


def test_fire_attack_does_not_ask_discard_or_damage_after_target_dies_on_reveal() -> None:
    runtime, rules, _recorder, ids, responder = _responder_runtime({1: (FIRE_ATTACK,), 2: (EVADE,)})
    state = runtime.state
    fire_attack = ids[1][0]
    target_card = ids[2][0]
    suit = state.cards[target_card].suit
    matching = next(
        card for card in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[card].suit == suit
    )
    state.move_cards((matching,), ZoneRef(ZoneKind.HAND, P1))
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "card_revealed" and event.targets == (P2,),
        P2,
    )
    responder.fire_reveal_script.append((P2, 0))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_fire_attack(P1, fire_attack, P2))

    assert outcome.status is TrickUseStatus.UNAVAILABLE
    assert outcome.revealed == target_card
    assert outcome.discarded is None and outcome.damage is None
    assert responder.fire_discard_asked == []
    assert not state.players[P2].alive
    assert state.hand(P1) == (matching,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (target_card, fire_attack)
    assert state.invariant_violations() == []


def test_fire_attack_skips_damage_if_target_dies_while_discard_settles() -> None:
    runtime, rules, _recorder, ids, responder = _responder_runtime({1: (FIRE_ATTACK,), 2: (EVADE,)})
    state = runtime.state
    fire_attack = ids[1][0]
    target_card = ids[2][0]
    suit = state.cards[target_card].suit
    matching = next(
        card for card in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[card].suit == suit
    )
    state.move_cards((matching,), ZoneRef(ZoneKind.HAND, P1))
    runtime.triggers = KillTargetOnEvent(
        lambda event: (
            event.timing == "cards_moved"
            and event.payload.get("reason")
            == "standard_military.tricks/Fire Attack discarded matching-suit card"
        ),
        P2,
    )
    responder.fire_reveal_script.append((P2, 0))
    responder.fire_discard_script.append((P1, 0))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_fire_attack(P1, fire_attack, P2))

    assert outcome.status is TrickUseStatus.UNAVAILABLE
    assert outcome.revealed == target_card
    assert outcome.discarded == matching and outcome.damage is None
    assert not state.players[P2].alive
    assert state.hand(P1) == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (matching, target_card, fire_attack)
    assert state.invariant_violations() == []
