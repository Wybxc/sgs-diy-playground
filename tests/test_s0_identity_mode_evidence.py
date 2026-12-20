"""Independent candidate evidence for production eight-player identity mode.

Expected role counts, health, dealing, visibility, terminal branches, rewards
and penalties are derived in this module from the selected historical-baseline
distillation rather than by calling the production identity contract functions.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, replace
from typing import Any

from sgs.contracts.ids import PlayerId
from sgs.contracts.trace import ChanceRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.standard_military.delayed import INDULGENCE
from sgs.rules.standard_military.identity import (
    IDENTITY_DEATH_EVENT,
    IDENTITY_ROLE_STREAM,
    IDENTITY_SETUP_EVENT,
    IDENTITY_VICTORY_EVENT,
    IdentitySetupOutcome,
    identity_deaths,
    identity_victory,
    setup_identity_game,
)
from sgs.rules.standard_military.observation import build_production_observation
from sgs.rules.standard_military.tricks import DUEL, INSIGHT, TrickCardRules
from tests.helpers import drive, enter_play
from tests.test_standard_military_identity_rules import (
    P1,
    P2,
    P3,
    P4,
    P8,
    PIDS,
    ROSTER,
    SILVER_LION,
    _events,
    _identity_runtime,
)
from tests.test_standard_military_identity_setup import _setup_runtime

EXPECTED_ROLE_COUNTS = (
    ("lord", 1),
    ("loyalist", 2),
    ("rebel", 4),
    ("renegade", 1),
)
HIDDEN_ROLE_TOKENS = ("loyalist", "rebel", "renegade")


@dataclass(frozen=True, slots=True)
class IdentitySetupObservation:
    seat_ids: tuple[int, ...]
    roles_by_seat: tuple[tuple[int, str], ...]
    lord: int
    health_by_seat: tuple[tuple[int, int, int], ...]
    hand_sizes: tuple[tuple[int, int], ...]
    distinct_hand_cards: int
    hand_zone_cards: int
    total_cards_before: int
    total_cards: int
    deck_count: int
    discard_count: int
    processing_count: int
    turn_order: tuple[int, ...]
    role_assignment: str
    role_chance_draws: int
    setup_event_count: int
    setup_event_lord: int
    setup_event_first: int
    setup_event_hand_size: int
    setup_event_dealt: tuple[int, ...]
    setup_event_exposes_hidden_roles: bool
    observer_role: str
    observer_own_role: str | None
    observer_other_own_roles: tuple[str | None, ...]
    publicly_revealed_roles: tuple[tuple[int, str], ...]
    hidden_other_hands: bool
    observer_hand_count_matches_all: bool


def _setup_violations(observation: IdentitySetupObservation) -> set[str]:
    """Check distilled sn=115 identity flow and public visibility constraints."""

    violations: set[str] = set()
    if observation.seat_ids != tuple(range(1, 9)):
        violations.add("S1")
    if observation.lord != 1 or observation.lord not in observation.seat_ids:
        violations.add("S1")
    roles = dict(observation.roles_by_seat)
    if roles.get(observation.lord) != "lord":
        violations.add("S1")
    role_counts = tuple(sorted(Counter(roles.values()).items()))
    if role_counts != EXPECTED_ROLE_COUNTS:
        violations.add("S1")

    expected_health = ((1, 5, 5), *((seat, 4, 4) for seat in range(2, 9)))
    if observation.health_by_seat != expected_health:
        violations.add("S2")
    if observation.turn_order != observation.seat_ids:
        violations.add("S2")

    if observation.hand_sizes != tuple((seat, 4) for seat in range(1, 9)):
        violations.add("S3")
    if (
        observation.distinct_hand_cards != 32
        or observation.hand_zone_cards != 32
        or observation.total_cards != observation.total_cards_before
        or observation.deck_count != observation.total_cards - 32
        or observation.discard_count
        or observation.processing_count
    ):
        violations.add("S3")

    expected_role_draws = 7 if observation.role_assignment == "random" else 0
    if (
        observation.role_assignment not in {"random", "explicit"}
        or observation.role_chance_draws != expected_role_draws
        or observation.setup_event_count != 1
        or observation.setup_event_lord != 1
        or observation.setup_event_first != 1
        or observation.setup_event_hand_size != 4
        or observation.setup_event_dealt != (4,) * 8
        or observation.setup_event_exposes_hidden_roles
    ):
        violations.add("S4")

    if roles.get(2) != observation.observer_role or observation.observer_own_role != roles.get(2):
        violations.add("S5")
    if any(role is not None for role in observation.observer_other_own_roles):
        violations.add("S5")
    if observation.publicly_revealed_roles != ((1, "lord"),):
        violations.add("S5")
    if not observation.hidden_other_hands or not observation.observer_hand_count_matches_all:
        violations.add("S5")
    return violations


def _observe_setup(
    runtime: Any,
    recorder: Any,
    outcome: IdentitySetupOutcome,
    *,
    total_cards_before: int,
    observer: PlayerId = P2,
) -> IdentitySetupObservation:
    state = runtime.state
    roles = tuple(sorted((int(player), role.value) for player, role in outcome.roles))
    roles_by_id = dict(roles)
    hands = tuple(
        (int(player), len(hand))
        for player, hand in sorted(
            ((view.id, state.hand(view.id)) for view in state.players.values()),
            key=lambda item: int(item[0]),
        )
    )
    events = _events(recorder)
    setup_events = [event for event in events if event.timing == IDENTITY_SETUP_EVENT]
    setup = setup_events[0] if len(setup_events) == 1 else None
    payload = {} if setup is None else setup.payload
    serialized_setup = json.dumps(
        {"summary": "" if setup is None else setup.summary, "payload": payload},
        ensure_ascii=False,
        sort_keys=True,
    )
    chance = [record for record in recorder.records if isinstance(record, ChanceRecord)]
    observation = build_production_observation(runtime, observer)
    views = {view.id: view for view in observation.players}
    own_role_view = views.get(observer)
    return IdentitySetupObservation(
        seat_ids=tuple(sorted(int(player.id) for player in state.players.values())),
        roles_by_seat=roles,
        lord=int(outcome.lord),
        health_by_seat=tuple(
            (int(player.id), player.health, player.max_health)
            for player in sorted(state.players.values(), key=lambda item: item.seat)
        ),
        hand_sizes=hands,
        distinct_hand_cards=len({card for player in PIDS for card in state.hand(player)}),
        hand_zone_cards=sum(len(state.hand(player)) for player in PIDS),
        total_cards_before=total_cards_before,
        total_cards=len(state.cards),
        deck_count=len(state.cards_in(ZoneRef(ZoneKind.DECK))),
        discard_count=len(state.cards_in(ZoneRef(ZoneKind.DISCARD))),
        processing_count=len(state.cards_in(ZoneRef(ZoneKind.PROCESSING))),
        turn_order=tuple(int(player) for player in outcome.turn_order),
        role_assignment=outcome.role_assignment,
        role_chance_draws=sum(
            int(isinstance(record, ChanceRecord) and record.stream == IDENTITY_ROLE_STREAM)
            for record in chance
        ),
        setup_event_count=len(setup_events),
        setup_event_lord=int(payload.get("lord", -1)),
        setup_event_first=int(payload.get("first_player", -1)),
        setup_event_hand_size=int(payload.get("initial_hand_size", -1)),
        setup_event_dealt=tuple(
            int(item["count"]) for item in payload.get("dealt", []) if isinstance(item, dict)
        ),
        setup_event_exposes_hidden_roles=any(
            token in serialized_setup for token in HIDDEN_ROLE_TOKENS
        ),
        observer_role=roles_by_id[int(observer)],
        observer_own_role=None if own_role_view is None else own_role_view.own_role,
        observer_other_own_roles=tuple(
            view.own_role for view in observation.players if view.id != observer
        ),
        publicly_revealed_roles=tuple(
            sorted(
                (int(view.id), view.revealed_role)
                for view in observation.players
                if view.revealed_role is not None
            )
        ),
        hidden_other_hands=all(
            view.hand is None for view in observation.players if view.id != observer
        ),
        observer_hand_count_matches_all=all(
            view.hand_count == len(state.hand(view.id)) for view in observation.players
        ),
    )


def _valid_setup_observation(
    roles: tuple[tuple[int, str], ...],
    *,
    role_assignment: str,
) -> IdentitySetupObservation:
    return IdentitySetupObservation(
        seat_ids=tuple(range(1, 9)),
        roles_by_seat=roles,
        lord=1,
        health_by_seat=((1, 5, 5), *((seat, 4, 4) for seat in range(2, 9))),
        hand_sizes=tuple((seat, 4) for seat in range(1, 9)),
        distinct_hand_cards=32,
        hand_zone_cards=32,
        total_cards_before=161,
        total_cards=161,
        deck_count=129,
        discard_count=0,
        processing_count=0,
        turn_order=tuple(range(1, 9)),
        role_assignment=role_assignment,
        role_chance_draws=7 if role_assignment == "random" else 0,
        setup_event_count=1,
        setup_event_lord=1,
        setup_event_first=1,
        setup_event_hand_size=4,
        setup_event_dealt=(4,) * 8,
        setup_event_exposes_hidden_roles=False,
        observer_role=dict(roles)[2],
        observer_own_role=dict(roles)[2],
        observer_other_own_roles=(None,) * 7,
        publicly_revealed_roles=((1, "lord"),),
        hidden_other_hands=True,
        observer_hand_count_matches_all=True,
    )


def test_production_identity_setup_matches_independent_source_constraints() -> None:
    explicit_roles = tuple(sorted((int(player), role.value) for player, role in ROSTER.items()))
    random_runtime, random_recorder = _setup_runtime(seed=13)
    random_total = len(random_runtime.state.cards)
    random_outcome = drive(random_runtime, setup_identity_game(random_runtime))
    random_observation = _observe_setup(
        random_runtime,
        random_recorder,
        random_outcome,
        total_cards_before=random_total,
    )
    assert _setup_violations(random_observation) == set(), random_observation

    explicit_runtime, explicit_recorder = _setup_runtime(seed=13)
    explicit_total = len(explicit_runtime.state.cards)
    explicit_outcome = drive(
        explicit_runtime,
        setup_identity_game(explicit_runtime, roles=ROSTER),
    )
    explicit_observation = _observe_setup(
        explicit_runtime,
        explicit_recorder,
        explicit_outcome,
        total_cards_before=explicit_total,
    )
    assert explicit_observation.roles_by_seat == explicit_roles
    assert _setup_violations(explicit_observation) == set(), explicit_observation


def test_identity_setup_counterfactual_mutations_are_rejected_by_same_oracle() -> None:
    roles = tuple(sorted((int(player), role.value) for player, role in ROSTER.items()))
    correct = _valid_setup_observation(roles, role_assignment="explicit")
    assert _setup_violations(correct) == set()
    assert "S1" in _setup_violations(replace(correct, roles_by_seat=(*roles[:-1], (8, "rebel"))))
    assert "S2" in _setup_violations(
        replace(correct, health_by_seat=((1, 4, 4), *correct.health_by_seat[1:]))
    )
    assert "S3" in _setup_violations(replace(correct, deck_count=130))
    assert "S3" in _setup_violations(replace(correct, discard_count=1))
    assert "S4" in _setup_violations(replace(correct, role_chance_draws=7))
    assert "S4" in _setup_violations(replace(correct, setup_event_exposes_hidden_roles=True))
    assert "S5" in _setup_violations(
        replace(correct, publicly_revealed_roles=((1, "lord"), (2, "loyalist")))
    )
    assert "S5" in _setup_violations(
        replace(correct, observer_other_own_roles=("rebel", *correct.observer_other_own_roles[1:]))
    )
    assert "S5" in _setup_violations(replace(correct, hidden_other_hands=False))


@dataclass(frozen=True, slots=True)
class ExpectedDeathOutcome:
    terminal_side: str | None
    terminal_reason: str | None
    terminal_winners: tuple[int, ...]
    reward_for: int | None
    reward_count: int
    forced_discard_for: int | None


def _independent_death_expectation(
    roles_by_seat: tuple[tuple[int, str], ...],
    *,
    alive_after: frozenset[int],
    deceased: int,
    killer: int | None,
) -> ExpectedDeathOutcome:
    """Derive the identity truth table and consequences without production helpers."""

    roles = dict(roles_by_seat)
    side: str | None = None
    reason: str | None = None
    winners: tuple[int, ...] = ()
    if 1 not in alive_after:
        if alive_after == {8} and roles.get(8) == "renegade":
            side, reason, winners = "renegade", "lone_renegade_survives_lord", (8,)
        else:
            side = "rebels"
            reason = "lord_dead_without_lone_renegade"
            winners = tuple(sorted(seat for seat, role in roles.items() if role == "rebel"))
    elif not any(roles.get(seat) in {"rebel", "renegade"} for seat in alive_after):
        side = "lord_side"
        reason = "all_rebels_and_renegades_dead"
        winners = tuple(
            sorted(seat for seat, role in roles.items() if role in {"lord", "loyalist"})
        )
    if side is not None:
        return ExpectedDeathOutcome(side, reason, winners, None, 0, None)
    reward_for = (
        killer
        if killer is not None and killer != deceased and roles.get(deceased) == "rebel"
        else None
    )
    forced_for = (
        1 if killer == 1 and killer != deceased and roles.get(deceased) == "loyalist" else None
    )
    return ExpectedDeathOutcome(
        None,
        None,
        (),
        reward_for,
        3 if reward_for is not None else 0,
        forced_for,
    )


@dataclass(frozen=True, slots=True)
class IdentityDeathObservation:
    roles_by_seat: tuple[tuple[int, str], ...]
    alive_after: frozenset[int]
    deceased: int
    killer: int | None
    revealed_role: str
    terminal_side: str | None
    terminal_reason: str | None
    terminal_winners: tuple[int, ...]
    identity_death_events: int
    victory_events: int
    death_events: int
    damage_after_events: int
    reward_draw_events: int
    settlement_records: int
    settlement_drawn: int
    cleanup_events: int
    cleanup_before_settlement: bool
    deceased_held_before: int
    deceased_held_after: int
    forced_discard_player: int | None
    forced_discard_count: int
    forced_discard_zones: tuple[str, ...] = ()
    forced_target_remaining: tuple[tuple[str, int], ...] = ()


def _death_violations(observation: IdentityDeathObservation) -> set[str]:
    """Check distilled sn=118 O terminal, cleanup, reward and visibility rules."""

    violations: set[str] = set()
    roles = dict(observation.roles_by_seat)
    if observation.revealed_role != roles.get(observation.deceased):
        violations.add("D1")
    expected = _independent_death_expectation(
        observation.roles_by_seat,
        alive_after=observation.alive_after,
        deceased=observation.deceased,
        killer=observation.killer,
    )
    if expected.terminal_side is not None:
        if (
            observation.terminal_side != expected.terminal_side
            or observation.terminal_reason != expected.terminal_reason
            or observation.terminal_winners != expected.terminal_winners
        ):
            violations.add("D2")
        if (
            observation.identity_death_events != 1
            or observation.victory_events != 1
            or observation.death_events != 0
            or observation.damage_after_events != 0
            or observation.reward_draw_events != 0
            or observation.settlement_records != 1
            or observation.settlement_drawn != 0
            or observation.cleanup_events != 0
            or observation.forced_discard_player is not None
            or observation.forced_discard_count != 0
            or observation.deceased_held_after != observation.deceased_held_before
        ):
            violations.add("D3")
        return violations

    if (
        observation.terminal_side is not None
        or observation.terminal_reason is not None
        or observation.terminal_winners
    ):
        violations.add("D2")
    if (
        observation.identity_death_events != 1
        or observation.victory_events != 0
        or observation.death_events != 1
        or observation.damage_after_events != 1
        or observation.settlement_records != 1
        or observation.cleanup_events != 1
        or not observation.cleanup_before_settlement
        or observation.deceased_held_after != 0
    ):
        violations.add("D4")
    if (
        observation.settlement_drawn != expected.reward_count
        or observation.reward_draw_events != int(expected.reward_count > 0)
    ):
        violations.add("D5")
    if expected.forced_discard_for is None:
        if (
            observation.forced_discard_player is not None
            or observation.forced_discard_count
            or observation.forced_discard_zones
        ):
            violations.add("D5")
    elif (
        observation.forced_discard_player != expected.forced_discard_for
        or observation.forced_discard_count <= 0
        or observation.forced_discard_zones != ("hand", "equipment", "judge")
        or any(count for _area, count in observation.forced_target_remaining)
    ):
        violations.add("D5")
    return violations


def _run_death_case(
    *,
    alive_before_kill: frozenset[PlayerId],
    deceased: PlayerId,
    killer: PlayerId,
    equip_silver_lion_for_lord: bool = False,
) -> tuple[IdentityDeathObservation, Any, Any]:
    hands: dict[int, tuple[str, ...]]
    if killer == deceased:
        hands = {int(deceased): (INSIGHT,)}
    else:
        hands = {
            int(killer): (DUEL, INSIGHT),
            int(deceased): (INSIGHT,),
        }
    runtime, _rules, recorder, ids = _identity_runtime(hands)
    state = runtime.state
    for player in PIDS:
        if player not in alive_before_kill:
            runtime.set_alive(player, False, reason="证据：置为已死亡参与者")
    if equip_silver_lion_for_lord:
        silver = next(
            card
            for card in state.cards_in(ZoneRef(ZoneKind.DECK))
            if state.cards[card].name == SILVER_LION
        )
        indulgence = next(
            card
            for card in state.cards_in(ZoneRef(ZoneKind.DECK))
            if state.cards[card].name == INDULGENCE
        )
        state.move_cards((silver,), ZoneRef(ZoneKind.EQUIPMENT, P1))
        state.move_cards((indulgence,), ZoneRef(ZoneKind.JUDGE, P1))
        runtime.change_health(P1, -1, reason="证据：白银狮子恢复样本")
    if state.players[deceased].alive:
        runtime.change_health(
            deceased,
            -(state.players[deceased].health - 1),
            reason="证据：使目标进入一击濒死",
        )
    held_before = (
        len(state.hand(deceased))
        + len(state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, deceased)))
        + len(state.cards_in(ZoneRef(ZoneKind.JUDGE, deceased)))
    )
    if killer == deceased:
        enter_play(runtime, deceased, 1)
        drive(runtime, _rules.context.resolve_damage(deceased, deceased, 1))
    else:
        enter_play(runtime, killer, 1)
        drive(runtime, TrickCardRules(runtime).use_duel(killer, ids[int(killer)][0], deceased))

    events = _events(recorder)
    settlements = identity_deaths(runtime)
    settlement_events = [event for event in events if event.timing == IDENTITY_DEATH_EVENT]
    settled = settlement_events[0] if len(settlement_events) == 1 else None
    payload = {} if settled is None else settled.payload
    victory_events = [event for event in events if event.timing == IDENTITY_VICTORY_EVENT]
    victory_payload = {} if len(victory_events) != 1 else victory_events[0].payload
    cleanup_events = [
        event
        for event in events
        if event.timing == "cards_moved"
        and event.payload.get("reason") == "死亡角色弃置手牌、装备区与判定区牌"
    ]
    forced = payload.get("forced_discard")
    forced_player = (
        int(forced["player"])
        if isinstance(forced, dict) and isinstance(forced.get("player"), int)
        else None
    )
    forced_zones = (
        tuple(str(zone) for zone in forced.get("zones", [])) if isinstance(forced, dict) else ()
    )
    forced_target = forced_player if forced_player is not None else int(killer)
    forced_remaining = (
        ("hand", len(state.hand(PlayerId(forced_target)))),
        (
            "equipment",
            len(state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, PlayerId(forced_target)))),
        ),
        ("judge", len(state.cards_in(ZoneRef(ZoneKind.JUDGE, PlayerId(forced_target))))),
    )
    last_settlement = settlements[-1] if settlements else None
    return (
        IdentityDeathObservation(
            roles_by_seat=tuple(
                sorted((int(player), role.value) for player, role in ROSTER.items())
            ),
            alive_after=frozenset(int(player.id) for player in state.alive_players()),
            deceased=int(deceased),
            killer=int(killer),
            revealed_role=str(payload.get("revealed_role", "")),
            terminal_side=None if "side" not in victory_payload else str(victory_payload["side"]),
            terminal_reason=(
                None if "reason" not in victory_payload else str(victory_payload["reason"])
            ),
            terminal_winners=tuple(int(player) for player in victory_payload.get("winners", [])),
            identity_death_events=len(settlement_events),
            victory_events=len(victory_events),
            death_events=sum(int(event.timing == "death") for event in events),
            damage_after_events=sum(int(event.timing == "damage.after") for event in events),
            reward_draw_events=sum(int(event.timing == "cards_drawn") for event in events),
            settlement_records=len(settlements),
            settlement_drawn=0 if last_settlement is None else len(last_settlement.drawn),
            cleanup_events=len(cleanup_events),
            cleanup_before_settlement=bool(
                cleanup_events and settled and cleanup_events[0].seq < settled.seq
            ),
            deceased_held_before=held_before,
            deceased_held_after=(
                len(state.hand(deceased))
                + len(state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, deceased)))
                + len(state.cards_in(ZoneRef(ZoneKind.JUDGE, deceased)))
            ),
            forced_discard_player=forced_player,
            forced_discard_count=0 if last_settlement is None else len(last_settlement.discarded),
            forced_discard_zones=forced_zones,
            forced_target_remaining=forced_remaining,
        ),
        runtime,
        state,
    )


def test_production_identity_death_cases_match_independent_source_constraints() -> None:
    cases = (
        (
            "lord_kills_last_threat",
            frozenset({P1, P3, P4}),
            P4,
            P1,
            False,
        ),
        (
            "lone_renegade_survives",
            frozenset({P1, P8}),
            P1,
            P8,
            False,
        ),
        (
            "lord_death_gives_rebels_victory",
            frozenset(PIDS),
            P1,
            P4,
            False,
        ),
        (
            "nonterminal_rebel_reward",
            frozenset(PIDS),
            P4,
            P1,
            False,
        ),
        (
            "lord_kills_loyalist_penalty",
            frozenset(PIDS),
            P2,
            P1,
            True,
        ),
        (
            "rebel_self_kill_no_reward",
            frozenset(PIDS),
            P4,
            P4,
            False,
        ),
    )
    for name, alive_before, deceased, killer, silver_lion in cases:
        observation, runtime, state = _run_death_case(
            alive_before_kill=alive_before,
            deceased=deceased,
            killer=killer,
            equip_silver_lion_for_lord=silver_lion,
        )
        assert _death_violations(observation) == set(), (name, observation)
        assert identity_victory(runtime) == runtime.terminal
        assert state.invariant_violations() == []
        if name == "lord_kills_loyalist_penalty":
            assert state.players[P1].health == 5
            assert state.hand(P1) == ()
            assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == ()
            assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P1)) == ()
            assert observation.forced_discard_zones == ("hand", "equipment", "judge")
            assert observation.forced_discard_count == 3


def test_identity_death_counterfactual_mutations_are_rejected_by_same_oracle() -> None:
    roles = tuple(sorted((int(player), role.value) for player, role in ROSTER.items()))
    reward = IdentityDeathObservation(
        roles_by_seat=roles,
        alive_after=frozenset({1, 2, 3, 5, 6, 7, 8}),
        deceased=4,
        killer=1,
        revealed_role="rebel",
        terminal_side=None,
        terminal_reason=None,
        terminal_winners=(),
        identity_death_events=1,
        victory_events=0,
        death_events=1,
        damage_after_events=1,
        reward_draw_events=1,
        settlement_records=1,
        settlement_drawn=3,
        cleanup_events=1,
        cleanup_before_settlement=True,
        deceased_held_before=1,
        deceased_held_after=0,
        forced_discard_player=None,
        forced_discard_count=0,
    )
    assert _death_violations(reward) == set()
    assert "D1" in _death_violations(replace(reward, revealed_role="loyalist"))
    assert "D2" in _death_violations(replace(reward, terminal_side="lord_side"))
    assert "D4" in _death_violations(replace(reward, cleanup_before_settlement=False))
    assert "D4" in _death_violations(replace(reward, deceased_held_after=1))
    assert "D5" in _death_violations(replace(reward, settlement_drawn=2))
    assert "D5" in _death_violations(replace(reward, forced_discard_player=1))

    terminal = IdentityDeathObservation(
        roles_by_seat=roles,
        alive_after=frozenset({1, 3}),
        deceased=4,
        killer=1,
        revealed_role="rebel",
        terminal_side="lord_side",
        terminal_reason="all_rebels_and_renegades_dead",
        terminal_winners=(1, 2, 3),
        identity_death_events=1,
        victory_events=1,
        death_events=0,
        damage_after_events=0,
        reward_draw_events=0,
        settlement_records=1,
        settlement_drawn=0,
        cleanup_events=0,
        cleanup_before_settlement=False,
        deceased_held_before=1,
        deceased_held_after=1,
        forced_discard_player=None,
        forced_discard_count=0,
    )
    assert _death_violations(terminal) == set()
    assert "D2" in _death_violations(replace(terminal, terminal_winners=(1, 2)))
    assert "D3" in _death_violations(replace(terminal, reward_draw_events=1))
    assert "D3" in _death_violations(replace(terminal, deceased_held_after=0))
