"""Independent evidence for production rated-turn round boundaries."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from sgs.contracts.ids import PlayerId
from sgs.rules.standard_military.identity import setup_identity_game
from tests.helpers import drive
from tests.test_standard_military_identity_setup import ROSTER, _setup_runtime

SEATS = tuple(range(1, 9))


@dataclass(frozen=True, slots=True)
class RoundBoundaryObservation:
    seat_ids: tuple[int, ...]
    initial_round: int
    round_leader: int
    plain_turns: tuple[tuple[int, int, bool], ...]
    extra_turn: tuple[int, int, bool]
    turns_after_extra: tuple[tuple[int, int, bool], ...]


def _expected_rated_turns(
    seat_ids: tuple[int, ...],
    *,
    start_index: int,
    count: int,
) -> tuple[tuple[int, int, bool], ...]:
    # The initial game round is 0; the first rated cycle is 1. Every wrap from
    # the final seat to the smallest-seat rated turn increments the round.
    size = len(seat_ids)
    return tuple(
        (seat_ids[(start_index + offset) % size], 1 + (start_index + offset) // size, False)
        for offset in range(count)
    )


def _round_violations(observation: RoundBoundaryObservation) -> set[str]:
    """Check sn=110 '#輪數' and the project's non-rated extra-turn extension."""

    violations: set[str] = set()
    if observation.initial_round != 0 or observation.round_leader != min(observation.seat_ids):
        violations.add("RB1")
    if observation.plain_turns != _expected_rated_turns(
        observation.seat_ids,
        start_index=0,
        count=10,
    ):
        violations.add("RB2")
    if observation.extra_turn != (observation.seat_ids[1], 1, True):
        violations.add("RB3")
    if observation.turns_after_extra != _expected_rated_turns(
        observation.seat_ids,
        start_index=1,
        count=9,
    ):
        violations.add("RB4")
    return violations


def _next_turn(scheduler: Any) -> tuple[int, int, bool]:
    first = scheduler.next_phase()
    assert first is not None
    result = (int(first.player), first.round_number, first.extra)
    for _ in range(len(scheduler.phases) - 1):
        assert scheduler.next_phase() is not None
    return result


def test_production_identity_rounds_advance_once_per_rated_cycle() -> None:
    plain_runtime, _ = _setup_runtime(seed=13)
    drive(plain_runtime, setup_identity_game(plain_runtime, roles=ROSTER))
    plain_scheduler = plain_runtime.scheduler
    initial_round = plain_scheduler.round_number
    plain_turns = tuple(_next_turn(plain_scheduler) for _ in range(10))

    extra_runtime, _ = _setup_runtime(seed=13)
    drive(extra_runtime, setup_identity_game(extra_runtime, roles=ROSTER))
    extra_scheduler = extra_runtime.scheduler
    assert _next_turn(extra_scheduler) == (1, 1, False)
    extra_scheduler.insert_extra_turn(PlayerId(2), new_round=False)
    extra_turn = _next_turn(extra_scheduler)
    turns_after_extra = tuple(_next_turn(extra_scheduler) for _ in range(9))
    observation = RoundBoundaryObservation(
        seat_ids=SEATS,
        initial_round=initial_round,
        round_leader=int(plain_scheduler.round_leader),
        plain_turns=plain_turns,
        extra_turn=extra_turn,
        turns_after_extra=turns_after_extra,
    )

    assert _round_violations(observation) == set(), observation
    assert plain_turns == (
        *((seat, 1, False) for seat in SEATS),
        (1, 2, False),
        (2, 2, False),
    )
    assert extra_turn == (2, 1, True)
    assert turns_after_extra == (
        *((seat, 1, False) for seat in range(2, 9)),
        (1, 2, False),
        (2, 2, False),
    )


def test_round_boundary_counterfactuals_are_rejected_by_same_oracle() -> None:
    plain = _expected_rated_turns(SEATS, start_index=0, count=10)
    after_extra = _expected_rated_turns(SEATS, start_index=1, count=9)
    correct = RoundBoundaryObservation(
        seat_ids=SEATS,
        initial_round=0,
        round_leader=1,
        plain_turns=plain,
        extra_turn=(2, 1, True),
        turns_after_extra=after_extra,
    )
    assert _round_violations(correct) == set()
    assert "RB1" in _round_violations(replace(correct, initial_round=1))
    assert "RB1" in _round_violations(replace(correct, round_leader=2))
    per_turn_bug = tuple(
        (player, index, extra) for index, (player, _round, extra) in enumerate(plain, start=1)
    )
    assert "RB2" in _round_violations(replace(correct, plain_turns=per_turn_bug))
    assert "RB3" in _round_violations(replace(correct, extra_turn=(2, 2, True)))
    cursor_shift_bug = (
        *((seat, 1, False) for seat in range(3, 9)),
        (1, 2, False),
        (2, 2, False),
        (3, 2, False),
    )
    assert "RB4" in _round_violations(replace(correct, turns_after_extra=cursor_shift_bug))
