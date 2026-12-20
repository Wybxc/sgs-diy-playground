"""Full-duty candidate evidence for the source-confirmed identity obligations.

The oracles in this module are written directly from the distilled historical
constraints (bahamut-2018.3-16 sn=115 A.1, A.2, A.4 and sn=118 O), without
calling production identity contract helpers to derive expected values.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from dataclasses import dataclass, replace
from itertools import combinations, product
from typing import Any

from sgs.contracts.ids import PlayerId
from sgs.engine.state import PlayerState, ZoneKind, ZoneRef
from sgs.rules.identity import Role, victory
from sgs.rules.standard_military.identity import (
    IDENTITY_ROLE_STREAM,
    IDENTITY_SETUP_EVENT,
    _draw_identity_roles,
    setup_identity_game,
)
from sgs.rules.standard_military.observation import build_production_observation
from tests.helpers import drive
from tests.test_standard_military_identity_setup import (
    P1,
    P2,
    P3,
    P4,
    P5,
    P6,
    P7,
    P8,
    PIDS,
    ROSTER,
    _setup_runtime,
)

EXPECTED_ROLE_MULTISET = {
    "lord": 1,
    "loyalist": 2,
    "rebel": 4,
    "renegade": 1,
}


@dataclass(frozen=True, slots=True)
class IdentitySetupFacts:
    seat_ids: tuple[int, ...]
    roles_by_seat: tuple[tuple[int, str], ...]
    health_by_seat: tuple[tuple[int, int, int], ...]
    hand_counts: tuple[tuple[int, int], ...]
    turn_order: tuple[int, ...]
    revealed_roles: tuple[tuple[int, str], ...]
    observer_own_role: str | None
    observer_other_own_roles: tuple[str | None, ...]
    hidden_other_hands: bool
    setup_payload: dict[str, Any]


def _setup_violations(facts: IdentitySetupFacts, *, base_health: int) -> set[str]:
    violations: set[str] = set()
    roles = dict(facts.roles_by_seat)
    if facts.seat_ids != tuple(range(1, 9)):
        violations.add("R1_SEATS")
    if facts.turn_order != tuple(range(1, 9)):
        violations.add("R2_LORD_FIRST")
    if facts.roles_by_seat[0] != (1, "lord"):
        violations.add("R2_LORD_FIRST")
    if Counter(roles.values()) != Counter(EXPECTED_ROLE_MULTISET):
        violations.add("R3_ROLE_MULTISET")
    expected_health = (
        (1, base_health + 1, base_health + 1),
        *((seat, base_health, base_health) for seat in range(2, 9)),
    )
    if facts.health_by_seat != expected_health:
        violations.add("H1_LORD_HEALTH")
    if facts.hand_counts != tuple((seat, 4) for seat in range(1, 9)):
        violations.add("R4_INITIAL_HANDS")
    if facts.revealed_roles != ((1, "lord"),):
        violations.add("V1_PUBLIC_IDENTITY")
    if facts.observer_own_role != roles.get(2):
        violations.add("V2_OWN_IDENTITY")
    if any(role is not None for role in facts.observer_other_own_roles):
        violations.add("V3_HIDDEN_LIVING_IDENTITY")
    if not facts.hidden_other_hands:
        violations.add("V4_HIDDEN_HANDS")
    serialized = str(facts.setup_payload)
    if any(token in serialized for token in ("loyalist", "rebel", "renegade")):
        violations.add("V5_SETUP_LEAK")
    return violations


def _setup_facts(runtime: Any, recorder: Any, outcome: Any) -> IdentitySetupFacts:
    state = runtime.state
    observation = build_production_observation(runtime, P2)
    views = {view.id: view for view in observation.players}
    setup_events = [
        record
        for record in recorder.records
        if getattr(record, "timing", None) == IDENTITY_SETUP_EVENT
    ]
    return IdentitySetupFacts(
        seat_ids=tuple(sorted(int(player.id) for player in state.players.values())),
        roles_by_seat=tuple(sorted((int(player), role.value) for player, role in outcome.roles)),
        health_by_seat=tuple(
            (int(player.id), player.health, player.max_health)
            for player in sorted(state.players.values(), key=lambda item: item.seat)
        ),
        hand_counts=tuple(
            (int(player), len(state.hand(player))) for player in sorted(PIDS, key=int)
        ),
        turn_order=tuple(int(player) for player in outcome.turn_order),
        revealed_roles=tuple(
            sorted(
                (int(view.id), view.revealed_role)
                for view in observation.players
                if view.revealed_role is not None
            )
        ),
        observer_own_role=views[P2].own_role,
        observer_other_own_roles=tuple(
            view.own_role for view in observation.players if view.id != P2
        ),
        hidden_other_hands=all(view.hand is None for view in observation.players if view.id != P2),
        setup_payload={} if not setup_events else dict(setup_events[0].payload),
    )


def _valid_setup_facts(*, base_health: int = 4) -> IdentitySetupFacts:
    roles = tuple(sorted((int(player), role.value) for player, role in ROSTER.items()))
    return IdentitySetupFacts(
        seat_ids=tuple(range(1, 9)),
        roles_by_seat=roles,
        health_by_seat=(
            (1, base_health + 1, base_health + 1),
            *((seat, base_health, base_health) for seat in range(2, 9)),
        ),
        hand_counts=tuple((seat, 4) for seat in range(1, 9)),
        turn_order=tuple(range(1, 9)),
        revealed_roles=((1, "lord"),),
        observer_own_role=dict(roles)[2],
        observer_other_own_roles=(None,) * 7,
        hidden_other_hands=True,
        setup_payload={"lord": 1, "first_player": 1, "initial_hand_size": 4},
    )


def test_role_roster_and_lord_health_follow_confirmed_identity_source() -> None:
    runtime, recorder = _setup_runtime(seed=31)
    for player in runtime.state.players.values():
        player.health = 3
        player.max_health = 3

    outcome = drive(runtime, setup_identity_game(runtime))
    facts = _setup_facts(runtime, recorder, outcome)

    assert _setup_violations(facts, base_health=3) == set()
    assert dict(facts.roles_by_seat)[1] == "lord"
    assert facts.health_by_seat[0] == (1, 4, 4)
    assert all(health == maximum == 3 for _seat, health, maximum in facts.health_by_seat[1:])
    assert len(runtime.state.cards) == 161
    assert len(runtime.state.cards_in(ZoneRef(ZoneKind.DECK))) == 129
    assert runtime.state.invariant_violations() == []


def test_identity_visibility_projection_follows_confirmed_identity_source() -> None:
    runtime, recorder = _setup_runtime(seed=37)
    outcome = drive(runtime, setup_identity_game(runtime, roles=ROSTER))
    facts = _setup_facts(runtime, recorder, outcome)
    assert _setup_violations(facts, base_health=4) == set()

    runtime.set_alive(P4, False, reason="source visibility evidence: dead non-lord")
    for observer in PIDS:
        observation = build_production_observation(runtime, observer)
        views = {view.id: view for view in observation.players}
        assert views[P1].revealed_role == "lord"
        assert views[P4].revealed_role == ROSTER[P4].value
        assert all(views[player].revealed_role is None for player in (P2, P3, P5, P6, P7, P8))
        assert views[observer].own_role == ROSTER[observer].value
        assert all(views[player].own_role is None for player in PIDS if player != observer)
        assert all(views[player].hand is None for player in PIDS if player != observer)


def _source_terminal(
    roles: dict[int, str], alive: frozenset[int]
) -> tuple[str, tuple[int, ...]] | None:
    if 1 not in alive:
        if alive == frozenset({8}) and roles[8] == "renegade":
            return "renegade", (8,)
        return "rebels", tuple(sorted(seat for seat, role in roles.items() if role == "rebel"))
    if not any(roles[seat] in {"rebel", "renegade"} for seat in alive):
        return "lord_side", tuple(
            sorted(seat for seat, role in roles.items() if role in {"lord", "loyalist"})
        )
    return None


def _terminal_violations(
    roles: dict[int, str],
    alive: frozenset[int],
    actual: tuple[str, tuple[int, ...]] | None,
) -> set[str]:
    expected = _source_terminal(roles, alive)
    if actual != expected:
        return {"T1_TERMINAL_TRUTH_TABLE"}
    return set()


def test_terminal_victory_truth_table_matches_confirmed_source_all_subsets() -> None:
    roles = {int(player): role.value for player, role in ROSTER.items()}
    ordered = list(range(1, 9))
    production_roles = {PlayerId(seat): Role(role) for seat, role in roles.items()}
    for mask in range(1 << 8):
        alive = frozenset(ordered[index] for index in range(8) if mask & (1 << index))
        result = victory(production_roles, alive={PlayerId(seat) for seat in alive})
        actual = (
            None
            if result is None
            else (result.side.value, tuple(sorted(int(player) for player in result.winners)))
        )
        assert _terminal_violations(roles, alive, actual) == set(), (alive, actual)


def test_identity_obligation_oracle_rejects_counterfactual_mutations() -> None:
    correct = _valid_setup_facts(base_health=4)
    assert _setup_violations(correct, base_health=4) == set()
    bad_roles = tuple(
        (seat, "rebel" if seat == 8 else role) for seat, role in correct.roles_by_seat
    )
    assert "R3_ROLE_MULTISET" in _setup_violations(
        replace(correct, roles_by_seat=bad_roles), base_health=4
    )
    assert "H1_LORD_HEALTH" in _setup_violations(
        replace(correct, health_by_seat=((1, 4, 4), *correct.health_by_seat[1:])),
        base_health=4,
    )
    assert "V1_PUBLIC_IDENTITY" in _setup_violations(
        replace(correct, revealed_roles=((1, "lord"), (2, "loyalist"))),
        base_health=4,
    )
    assert "V4_HIDDEN_HANDS" in _setup_violations(
        replace(correct, hidden_other_hands=False), base_health=4
    )
    roles = {int(player): role.value for player, role in ROSTER.items()}
    alive = frozenset({2, 3})
    assert _terminal_violations(roles, alive, ("rebels", (4, 5, 6, 7))) == set()
    assert "T1_TERMINAL_TRUTH_TABLE" in _terminal_violations(roles, alive, ("lord_side", (1, 2, 3)))


def _independent_role_assignment_distribution() -> dict[tuple[str, ...], int]:
    """All legal seat-ordered role assignments and exact uniform multiplicity."""

    non_lord = list(range(1, 8))
    total_choice_sequences = 1
    for count in range(8, 1, -1):
        total_choice_sequences *= count
    outcomes: set[tuple[str, ...]] = set()
    for loyalists in combinations(non_lord, 2):
        loyalist_set = set(loyalists)
        remaining = [seat for seat in non_lord if seat not in loyalist_set]
        for renegade in remaining:
            rebels = frozenset(remaining) - {renegade}
            seats = ["lord", *("rebel" for _ in range(7))]
            for seat in loyalist_set:
                seats[seat] = "loyalist"
            seats[renegade] = "renegade"
            for seat in rebels:
                seats[seat] = "rebel"
            outcomes.add(tuple(seats))
    assert len(outcomes) == 105
    assert total_choice_sequences % len(outcomes) == 0
    multiplicity = total_choice_sequences // len(outcomes)
    return {outcome: multiplicity for outcome in sorted(outcomes)}


@dataclass(frozen=True, slots=True)
class RoleDealObservation:
    total_sequences: int
    counts: tuple[tuple[tuple[str, ...], int], ...]


def _role_deal_violations(observation: RoleDealObservation) -> set[str]:
    expected = _independent_role_assignment_distribution()
    actual = dict(observation.counts)
    violations: set[str] = set()
    if observation.total_sequences != sum(actual.values()):
        violations.add("D1_CHOICE_SEQUENCE_TOTAL")
    if any(assignment[0] != "lord" for assignment in actual):
        violations.add("D2_LORD_SEAT")
    if any(Counter(assignment) != Counter(EXPECTED_ROLE_MULTISET) for assignment in actual):
        violations.add("D3_ROLE_MULTISET")
    if set(actual) != set(expected):
        violations.add("D4_LEGAL_ASSIGNMENT_COVERAGE")
    if any(actual.get(assignment) != multiplicity for assignment, multiplicity in expected.items()):
        violations.add("D5_UNIFORM_MULTIPLICITY")
    return violations


class _ScriptedRoleChance:
    """Supply one complete Fisher-Yates choice vector while checking request shape."""

    def __init__(self, choices: tuple[int, ...]) -> None:
        self._choices = iter(choices)
        self._expected_upper = 7

    async def random_int(self, stream: str, lower: int, upper: int, purpose: str) -> int:
        assert stream == IDENTITY_ROLE_STREAM
        assert lower == 0 and upper == self._expected_upper
        assert purpose
        self._expected_upper -= 1
        return next(self._choices)


async def _enumerate_production_role_deals() -> RoleDealObservation:
    players = tuple(
        PlayerState(PlayerId(seat), f"seat-{seat}", seat, health=4, max_health=4)
        for seat in range(1, 9)
    )
    counts: Counter[tuple[str, ...]] = Counter()
    total = 0
    for choices in product(*(range(index + 1) for index in range(7, 0, -1))):
        runtime: Any = _ScriptedRoleChance(choices)
        roles = await _draw_identity_roles(runtime, players)
        counts[tuple(roles[player.id].value for player in players)] += 1
        total += 1
    return RoleDealObservation(total, tuple(sorted(counts.items())))


def test_role_assignment_uniform_over_all_40320_choice_sequences_and_rejects_bias() -> None:
    observation = asyncio.run(_enumerate_production_role_deals())
    assert _role_deal_violations(observation) == set()
    assert observation.total_sequences == 40320
    assert len(observation.counts) == 105
    assert {count for _assignment, count in observation.counts} == {384}

    counts = dict(observation.counts)
    first, second = list(counts)[:2]
    biased = dict(counts)
    biased[first] += 1
    biased[second] -= 1
    assert "D5_UNIFORM_MULTIPLICITY" in _role_deal_violations(
        RoleDealObservation(observation.total_sequences, tuple(sorted(biased.items())))
    )
    bad_lord = tuple(
        ((("rebel", *assignment[1:]), count) if assignment[0] == "lord" else (assignment, count))
        for assignment, count in observation.counts
    )
    assert {"D2_LORD_SEAT", "D4_LEGAL_ASSIGNMENT_COVERAGE"} <= _role_deal_violations(
        RoleDealObservation(observation.total_sequences, bad_lord)
    )
    truncated = RoleDealObservation(
        observation.total_sequences - 1,
        observation.counts[:-1],
    )
    assert {"D4_LEGAL_ASSIGNMENT_COVERAGE", "D5_UNIFORM_MULTIPLICITY"} <= _role_deal_violations(
        truncated
    )
