from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import (
    CardTransfer,
    GameState,
    IllegalMoveError,
    PlayerState,
    ZoneKind,
    ZoneRef,
)
from sgs.rules.fixture.cards import fixture_deck

DECK = ZoneRef(ZoneKind.DECK)
DISCARD = ZoneRef(ZoneKind.DISCARD)
HAND1 = ZoneRef(ZoneKind.HAND, PlayerId(1))


def fresh_state(card_count: int = 12) -> GameState:
    cards = fixture_deck()[:card_count]
    state = GameState(
        cards,
        (
            PlayerState(PlayerId(1), "关羽", 0, 4, 4),
            PlayerState(PlayerId(2), "张飞", 1, 4, 4),
        ),
    )
    state.place_new_cards(tuple(card.id for card in cards), DECK)
    return state


def test_batch_move_updates_zones_and_locations_together() -> None:
    state = fresh_state()
    moves = state.move_cards((CardId(2), CardId(5)), HAND1)
    assert state.hand(PlayerId(1)) == (CardId(2), CardId(5))
    assert state.cards_in(DECK) == tuple(CardId(i) for i in (1, 3, 4, 6, 7, 8, 9, 10, 11, 12))
    assert [(move.card, move.from_zone, move.to_zone) for move in moves] == [
        (CardId(2), DECK, HAND1),
        (CardId(5), DECK, HAND1),
    ]
    assert state.invariant_violations() == []


def test_top_placement_preserves_batch_order() -> None:
    state = fresh_state(6)
    state.move_cards((CardId(2), CardId(4), CardId(5)), HAND1)
    state.move_cards((CardId(4), CardId(2)), DECK, placement="top")
    assert state.cards_in(DECK) == (
        CardId(4),
        CardId(2),
        CardId(1),
        CardId(3),
        CardId(6),
    )
    assert state.invariant_violations() == []


def test_invalid_batch_leaves_every_zone_unchanged() -> None:
    state = fresh_state()
    before = state.snapshot()
    invalid_calls = [
        lambda: state.move_cards((CardId(1), CardId(999)), HAND1),
        lambda: state.move_cards((CardId(1), CardId(1)), HAND1),
        lambda: state.move_cards((CardId(1),), ZoneRef(ZoneKind.HAND, PlayerId(99))),
        lambda: state.move_cards((CardId(1),), ZoneRef(ZoneKind.DECK)),
        lambda: state.move_cards((CardId(1), CardId(1000)), DISCARD),
    ]
    for call in invalid_calls:
        with pytest.raises((IllegalMoveError, KeyError)):
            call()
        assert state.snapshot() == before
        assert state.invariant_violations() == []


def test_cards_cannot_be_placed_twice_during_setup() -> None:
    state = fresh_state(3)
    with pytest.raises(IllegalMoveError):
        state.place_new_cards((CardId(1),), HAND1)
    assert state.invariant_violations() == []


@given(st.lists(st.integers(1, 20), min_size=0, max_size=20, unique=True))
def test_arbitrary_batches_keep_each_physical_card_in_exactly_one_zone(ids: list[int]) -> None:
    state = fresh_state(20)
    original = {card for card in state.cards}
    selected = tuple(CardId(value) for value in ids)
    state.move_cards(selected, HAND1)
    assert state.invariant_violations() == []
    assert set(state.zones[DECK]) | set(state.zones[HAND1]) == original
    assert set(state.zones[DECK]) & set(state.zones[HAND1]) == set()
    state.move_cards(selected, DISCARD)
    assert state.invariant_violations() == []
    assert set(state.cards_in(DISCARD)) == set(selected)


def make_scheduler() -> tuple[TurnScheduler, set[PlayerId]]:
    alive = {PlayerId(1), PlayerId(2), PlayerId(3)}
    return (
        TurnScheduler(
            ("prepare", "play", "end"),
            (PlayerId(1), PlayerId(2), PlayerId(3)),
            lambda p: p in alive,
        ),
        alive,
    )


def test_scheduler_cycles_live_players_and_allocates_unique_instances() -> None:
    scheduler, alive = make_scheduler()
    jobs = [scheduler.next_phase() for _ in range(3)]
    assert all(job is not None for job in jobs)
    sequence = [(job.player, job.phase) for job in jobs if job is not None]
    assert sequence == [
        (PlayerId(1), "prepare"),
        (PlayerId(1), "play"),
        (PlayerId(1), "end"),
    ]
    alive.remove(PlayerId(2))
    rest = [scheduler.next_phase() for _ in range(3)]
    assert [(job.player, job.phase) for job in rest if job is not None] == [
        (PlayerId(3), "prepare"),
        (PlayerId(3), "play"),
        (PlayerId(3), "end"),
    ]
    ids = [job.phase_id for job in jobs if job is not None]
    assert len(ids) == len(set(ids))


def test_scheduler_records_skip_reason_and_does_not_return_skipped_phase() -> None:
    scheduler, _alive = make_scheduler()
    first = scheduler.next_phase()
    assert first is not None
    upcoming = scheduler.next_phase()
    assert upcoming is not None and upcoming.phase == "play"
    # The scheduler has already returned `upcoming`; skip a queued phase instead.
    second_turn_prepare_id = first.phase_id + 3
    scheduler.schedule_skip(second_turn_prepare_id, "prevented by test")
    following = scheduler.next_phase()
    assert following is not None and following.phase == "end"
    next_after = scheduler.next_phase()
    assert next_after is not None
    assert (next_after.player, next_after.phase) == (PlayerId(2), "play")
    assert scheduler.skipped[-1].phase_id == second_turn_prepare_id
    assert scheduler.skipped[-1].reason == "prevented by test"
    assert scheduler.skipped[-1].player == PlayerId(2)


def test_skip_current_phase_and_invalid_skip_states() -> None:
    scheduler, _alive = make_scheduler()
    with pytest.raises(RuntimeError, match="no current phase"):
        scheduler.skip_current("nothing")
    job = scheduler.next_phase()
    assert job is not None
    with pytest.raises(RuntimeError, match="before-start window"):
        scheduler.skip_current("outside window")
    scheduler.begin_before_start(job)
    with pytest.raises(RuntimeError, match="already open"):
        scheduler.begin_before_start(job)
    scheduler.skip_current("already in progress")
    assert scheduler.current is None
    assert scheduler.before_start_job is None
    assert scheduler.skipped[-1].phase_id == job.phase_id
    assert scheduler.skipped[-1].reason == "already in progress"
    next_job = scheduler.next_phase()
    assert next_job is not None
    scheduler.schedule_skip(next_job.phase_id, "first")
    with pytest.raises(ValueError, match="already marked"):
        scheduler.schedule_skip(next_job.phase_id, "again")


def test_schedule_turn_phase_skip_targets_the_first_queued_matching_phase() -> None:
    scheduler, _alive = make_scheduler()
    first = scheduler.next_phase()
    assert first is not None and first.phase == "prepare"
    skipped_id = scheduler.schedule_turn_phase_skip(PlayerId(1), "play", "delayed trick")
    follow_up = scheduler.next_phase()
    assert follow_up is not None and follow_up.phase == "end"
    assert scheduler.skipped[-1].phase_id == skipped_id
    assert scheduler.skipped[-1].phase == "play"
    assert scheduler.skipped[-1].reason == "delayed trick"
    with pytest.raises(ValueError, match="non-empty reason"):
        scheduler.schedule_turn_phase_skip(PlayerId(1), "draw", "  ")
    with pytest.raises(ValueError, match="no queued 'judge' phase"):
        scheduler.schedule_turn_phase_skip(PlayerId(1), "judge", "absent")
    with pytest.raises(ValueError, match="no queued"):
        scheduler.schedule_turn_phase_skip(PlayerId(9), "draw", "absent")


def test_extra_phases_insert_before_the_remaining_current_turn() -> None:
    scheduler, _alive = make_scheduler()
    first = scheduler.next_phase()
    assert first is not None and first.phase == "prepare"
    inserted = scheduler.insert_extra_phases(
        first.player, ("extra_one", "extra_two"), round_number=first.round_number
    )
    assert len(inserted) == 2
    jobs = [scheduler.next_phase() for _ in range(4)]
    assert [(job.phase, job.extra) for job in jobs if job is not None] == [
        ("extra_one", True),
        ("extra_two", True),
        ("play", False),
        ("end", False),
    ]
    assert all(
        job.player == PlayerId(1) and job.turn_id == first.turn_id
        for job in jobs
        if job is not None
    )


def test_extra_turns_run_after_the_current_turn_before_normal_rotation() -> None:
    scheduler, _alive = make_scheduler()
    first = scheduler.next_phase()
    assert first is not None
    scheduler.insert_extra_turn(PlayerId(3), new_round=True)
    seen: list[tuple[PlayerId, bool, int]] = []
    for _ in range(6):
        job = scheduler.next_phase()
        assert job is not None
        seen.append((job.player, job.extra, job.round_number))
    # The already running turn finishes, then player 3's extra turn starts a new round.
    assert seen[:2] == [
        (PlayerId(1), False, first.round_number),
        (PlayerId(1), False, first.round_number),
    ]
    assert [entry[0] for entry in seen[2:]] == [PlayerId(3)] * 3 + [PlayerId(2)]
    assert all(entry[1] for entry in seen[2:5])
    assert not seen[5][1]
    assert all(entry[2] == first.round_number + 1 for entry in seen[2:5])
    # Player 2's normal rated turn follows player 1 in the same cycle, so the
    # explicit extra-turn round bump does not make the round advance again.
    assert seen[5][2] == first.round_number + 1


def test_normal_rounds_advance_once_per_living_cycle_not_per_turn() -> None:
    scheduler, _alive = make_scheduler()
    starts: list[tuple[PlayerId, int]] = []
    for _ in range(6):
        first = scheduler.next_phase()
        assert first is not None
        starts.append((first.player, first.round_number))
        for _ in range(len(scheduler.phases) - 1):
            assert scheduler.next_phase() is not None

    assert starts == [
        (PlayerId(1), 1),
        (PlayerId(2), 1),
        (PlayerId(3), 1),
        (PlayerId(1), 2),
        (PlayerId(2), 2),
        (PlayerId(3), 2),
    ]
    assert [
        (player, round_number, extra)
        for _turn, player, round_number, extra in scheduler.turns_started
    ] == [
        (PlayerId(1), 1, False),
        (PlayerId(2), 1, False),
        (PlayerId(3), 1, False),
        (PlayerId(1), 2, False),
        (PlayerId(2), 2, False),
        (PlayerId(3), 2, False),
    ]


def test_round_boundary_survives_dead_leader_and_respects_explicit_round_leader() -> None:
    scheduler, alive = make_scheduler()
    alive.remove(PlayerId(1))
    starts: list[tuple[PlayerId, int]] = []
    for _ in range(4):
        first = scheduler.next_phase()
        assert first is not None
        starts.append((first.player, first.round_number))
        for _ in range(len(scheduler.phases) - 1):
            assert scheduler.next_phase() is not None
    assert starts == [
        (PlayerId(2), 1),
        (PlayerId(3), 1),
        (PlayerId(2), 2),
        (PlayerId(3), 2),
    ]

    reordered_alive = {PlayerId(1), PlayerId(2), PlayerId(3)}
    reordered = TurnScheduler(
        ("prepare", "play", "end"),
        (PlayerId(2), PlayerId(3), PlayerId(1)),
        lambda player: player in reordered_alive,
        round_leader=PlayerId(1),
    )
    reordered_starts: list[tuple[PlayerId, int]] = []
    for _ in range(4):
        first = reordered.next_phase()
        assert first is not None
        reordered_starts.append((first.player, first.round_number))
        for _ in range(2):
            assert reordered.next_phase() is not None
    assert reordered_starts == [
        (PlayerId(2), 1),
        (PlayerId(3), 1),
        (PlayerId(1), 2),
        (PlayerId(2), 2),
    ]


def test_scheduler_rejects_duplicate_turn_order_and_unknown_round_leader() -> None:
    with pytest.raises(ValueError, match="duplicate players"):
        TurnScheduler(
            ("prepare",),
            (PlayerId(1), PlayerId(1)),
            lambda _player: True,
        )
    with pytest.raises(ValueError, match="round leader"):
        TurnScheduler(
            ("prepare",),
            (PlayerId(1),),
            lambda _player: True,
            round_leader=PlayerId(2),
        )


def test_simultaneous_transfer_uses_pre_and_post_indices_and_rejects_bad_second_leg() -> None:
    state = fresh_state(6)
    c1, c2, c3, c4, c5, c6 = state.cards_in(DECK)
    state.move_cards((c2, c4, c6), HAND1)
    before = state.snapshot()
    for bad in (
        CardTransfer((c1,), DECK),
        CardTransfer((c2,), ZoneRef(ZoneKind.HAND, PlayerId(99))),
        CardTransfer((c2, CardId(999)), DECK),
        CardTransfer((c3,), HAND1),
        CardTransfer((), DISCARD),
    ):
        with pytest.raises(IllegalMoveError):
            state.move_cards((c1,), HAND1, simultaneous=(bad,))
        assert state.snapshot() == before
        assert state.invariant_violations() == []

    moved = state.move_cards((c5, c1), HAND1, simultaneous=(CardTransfer((c6, c2), DECK, "top"),))
    assert state.cards_in(HAND1) == (c4, c5, c1)
    assert state.cards_in(DECK) == (c6, c2, c3)
    assert [(m.card, m.from_index, m.to_index) for m in moved] == [
        (c5, 2, 1),
        (c1, 0, 2),
        (c6, 2, 0),
        (c2, 0, 1),
    ]
    assert state.invariant_violations() == []
