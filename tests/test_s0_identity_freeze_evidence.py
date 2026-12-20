"""Full-duty candidate evidence for the source-confirmed identity obligations.

The oracles in this module are written directly from the distilled historical
constraints (bahamut-2018.3-16 sn=115 A.1, A.2, A.4 and sn=118 O), without
calling production identity contract helpers to derive expected values.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from typing import Any

from sgs.contracts.ids import PlayerId
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.identity import Role, victory
from sgs.rules.standard_military.identity import (
    IDENTITY_SETUP_EVENT,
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
