"""Production eight-seat identity opening setup, role dealing and dealing cards."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from typing import Any, cast

import pytest

from generals.liu_bei import JIJIANG as LIU_BEI_JIJIANG
from generals.liu_bei import RENDE, LiuBei
from generals.sun_quan import JIUYUAN, SunQuan
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import ChanceRecord, EventRecord, StateRecord
from sgs.engine.randomness import SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import GameState, PlayerState, SkillGrant, ZoneKind, ZoneRef
from sgs.rules.identity import IdentityContractError, Role
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military import build_target_deck
from sgs.rules.standard_military.identity import (
    IDENTITY_ROLE_STREAM,
    IDENTITY_SETUP_EVENT,
    IdentitySetupOutcome,
    identity_roster,
    setup_identity_game,
)
from sgs.rules.standard_military.loop import PHASE_START_EVENT, run_game
from sgs.rules.standard_military.observation import build_production_observation
from sgs.rules.standard_military.phases import TURN_PHASES
from sgs.rules.standard_military.play import install_standard_military_session
from sgs.simulation.runner import build_observation
from sgs.strategy.sdk.oracle import PolicyDecisionOracle
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, drive, first_option

P1, P2, P3, P4, P5, P6, P7, P8 = (PlayerId(index) for index in range(1, 9))
PIDS = (P1, P2, P3, P4, P5, P6, P7, P8)
SEATS = tuple(range(1, 9))
ROSTER: dict[PlayerId, Role] = {
    P1: Role.LORD,
    P2: Role.LOYALIST,
    P3: Role.LOYALIST,
    P4: Role.REBEL,
    P5: Role.REBEL,
    P6: Role.REBEL,
    P7: Role.REBEL,
    P8: Role.RENEGADE,
}


def _accept_first(
    _observation: Observation, _request: DecisionRequest, choice: ChoiceView
) -> Selection:
    if choice.kind == "optional":
        child = choice.children[0]
        return Selection("some", items=(pick(child.options[0].handle),))
    return first_option(choice)


def _setup_runtime(
    *,
    seed: int = 13,
    card_count: int | None = None,
    seats: tuple[int, ...] = SEATS,
    prepare: Callable[[GameState], None] | None = None,
    rules: RuleBook | None = None,
    generals: tuple[str, ...] | None = None,
) -> tuple[GameRuntime, MemoryRecorder]:
    cards = build_target_deck()
    if card_count is not None:
        cards = cards[:card_count]
    if generals is None:
        players = tuple(
            PlayerState(PlayerId(seat), f"seat-{seat}", seat, health=4, max_health=4)
            for seat in seats
        )
    else:
        if rules is None or len(generals) != len(seats):
            raise AssertionError("general identity setup needs matching rules and eight seats")
        assigned: list[PlayerState] = []
        next_instance = 1
        for seat, general_name in zip(seats, generals, strict=True):
            definition = rules.bundle.general(general_name)
            grants: list[SkillGrant] = []
            for skill in definition.initial_skills:
                grants.append(SkillGrant(next_instance, skill))
                next_instance += 1
            assigned.append(
                PlayerState(
                    PlayerId(seat),
                    definition.name,
                    seat,
                    health=definition.max_health,
                    max_health=definition.max_health,
                    skills=grants,
                    faction=definition.faction,
                    gender=definition.gender,
                    general_id=definition.id,
                )
            )
        players = tuple(assigned)
    state = GameState(cards, players)
    state.place_new_cards(tuple(card.id for card in cards), ZoneRef(ZoneKind.DECK))
    if prepare is not None:
        prepare(state)
    empty_rules = RuleBook(ContentRegistry().resolve()) if rules is None else rules
    recorder = MemoryRecorder()
    selected_policies: dict[PlayerId, Any] = {
        player.id: ScriptedPolicy(_accept_first) for player in players
    }
    runtime = GameRuntime(
        game_id="identity-setup-test",
        rules_version="identity-setup-not-admitted",
        seed=seed,
        state=state,
        scheduler=TurnScheduler(
            TURN_PHASES,
            tuple(player.id for player in players),
            lambda who: state.players[who].alive,
        ),
        triggers=empty_rules,
        decision_oracle=PolicyDecisionOracle(selected_policies),
        chance_oracle=SeededChanceOracle(seed),
        recorder=recorder,
        observer=build_observation,
    )
    install_standard_military_session(runtime)
    return runtime, recorder


def _reject(
    runtime: GameRuntime,
    recorder: MemoryRecorder,
    match: str,
    *,
    roles: dict[PlayerId, Role] | None = None,
) -> None:
    before_state = runtime.state.snapshot()
    before_records = list(recorder.records)
    before_scheduler = (
        runtime.scheduler.phases,
        runtime.scheduler.order,
        runtime.scheduler.current,
    )
    before_observer = runtime.observer
    with pytest.raises(IdentityContractError, match=match):
        drive(runtime, setup_identity_game(runtime, roles=roles))
    assert runtime.state.snapshot() == before_state
    assert recorder.records == before_records
    assert (
        runtime.scheduler.phases,
        runtime.scheduler.order,
        runtime.scheduler.current,
    ) == before_scheduler
    assert runtime.observer is before_observer


def test_setup_identity_game_deals_roles_shuffles_and_deals_four_cards() -> None:
    runtime, recorder = _setup_runtime()
    state = runtime.state

    outcome = drive(runtime, setup_identity_game(runtime))

    assert isinstance(outcome, IdentitySetupOutcome)
    assert outcome.role_assignment == "random"
    assert outcome.lord == P1
    assert tuple(player for player, _role in outcome.roles) == PIDS
    roles = dict(outcome.roles)
    assert roles[P1] is Role.LORD
    assert Counter(roles.values()) == Counter(
        {Role.LORD: 1, Role.LOYALIST: 2, Role.REBEL: 4, Role.RENEGADE: 1}
    )
    assert all(state.players[player].role == roles[player].value for player in PIDS)
    assert (state.players[P1].health, state.players[P1].max_health) == (5, 5)
    assert all(
        (state.players[player].health, state.players[player].max_health) == (4, 4)
        for player in PIDS
        if player != P1
    )
    assert identity_roster(state) == roles
    assert outcome.turn_order == PIDS
    assert runtime.scheduler.phases == TURN_PHASES
    assert runtime.scheduler.order == PIDS
    assert runtime.scheduler.current is None
    assert runtime.observer is build_production_observation

    dealt = dict(outcome.hands)
    assert tuple(player for player, _cards in outcome.hands) == PIDS
    seen: list[CardId] = []
    for player in PIDS:
        hand = state.hand(player)
        assert hand == dealt[player] and len(hand) == 4
        assert all(state.location_of(card).kind is ZoneKind.HAND for card in hand)
        seen.extend(hand)
    assert len(set(seen)) == 32
    assert len(state.cards_in(ZoneRef(ZoneKind.DECK))) == 161 - 32
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []

    observation = build_production_observation(runtime, P2)
    views = {view.id: view for view in observation.players}
    assert views[P1].revealed_role == "lord"
    assert all(views[player].revealed_role is None for player in PIDS if player != P1)
    assert views[P2].own_role == roles[P2].value
    assert views[P4].own_role is None
    own_hand = views[P2].hand
    assert own_hand is not None
    assert [card.id for card in own_hand] == list(dealt[P2])
    assert all(views[player].hand is None for player in PIDS if player != P2)
    assert all(views[player].hand_count == 4 for player in PIDS)

    chance = [record for record in recorder.records if isinstance(record, ChanceRecord)]
    role_chance = [record for record in chance if record.stream == IDENTITY_ROLE_STREAM]
    assert len(role_chance) == 7
    assert all(record.purpose == "standard_military.identity/deal-role" for record in role_chance)
    assert sum(1 for record in chance if record.stream == "shuffle:deck") == 160
    states = [record for record in recorder.records if isinstance(record, StateRecord)]
    role_states = [
        record
        for record in states
        if record.reason == "standard_military.identity/setup assign roles"
    ]
    assert len(role_states) == 8
    assert sum(1 for record in states if record.reason.endswith("setup lord health bonus")) == 2
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    draws = [event for event in events if event.timing == "cards_drawn"]
    assert [(event.actor, event.payload["count"]) for event in draws] == [
        (player, 4) for player in PIDS
    ]
    setup_events = [event for event in events if event.timing == IDENTITY_SETUP_EVENT]
    assert len(setup_events) == 1
    setup = setup_events[0]
    assert setup.actor == P1 and setup.targets == (P1,)
    assert setup.payload == {
        "lord": int(P1),
        "first_player": int(P1),
        "role_assignment": "random",
        "initial_hand_size": 4,
        "dealt": [{"player": int(player), "count": 4} for player in PIDS],
    }
    assert "loyalist" not in str(setup.payload)
    assert "rebel" not in str(setup.payload)
    assert recorder.ordered() == tuple(recorder.records)


def test_setup_identity_random_roles_and_hands_are_seed_deterministic() -> None:
    first_runtime, first_recorder = _setup_runtime(seed=42)
    second_runtime, second_recorder = _setup_runtime(seed=42)

    first = drive(first_runtime, setup_identity_game(first_runtime))
    second = drive(second_runtime, setup_identity_game(second_runtime))

    assert first == second
    assert first_runtime.state.snapshot() == second_runtime.state.snapshot()
    assert first_recorder.records == second_recorder.records

    role_orders: set[tuple[Role, ...]] = set()
    hand_orders: set[tuple[tuple[CardId, ...], ...]] = set()
    for seed in range(16):
        runtime, _recorder = _setup_runtime(seed=seed)
        outcome = drive(runtime, setup_identity_game(runtime))
        assert outcome.lord == P1
        assert dict(outcome.roles)[P1] is Role.LORD
        role_orders.add(tuple(role for _player, role in outcome.roles))
        hand_orders.add(tuple(cards for _player, cards in outcome.hands))
    assert len(role_orders) > 1
    assert len(hand_orders) > 1


def test_setup_identity_explicit_roles_skip_role_randomness() -> None:
    runtime, recorder = _setup_runtime(seed=13)

    outcome = drive(runtime, setup_identity_game(runtime, roles=ROSTER))

    assert outcome.role_assignment == "explicit"
    assert dict(outcome.roles) == ROSTER
    assert identity_roster(runtime.state) == ROSTER
    assert (runtime.state.players[P1].health, runtime.state.players[P1].max_health) == (5, 5)
    assert all(len(runtime.state.hand(player)) == 4 for player in PIDS)
    chance = [record for record in recorder.records if isinstance(record, ChanceRecord)]
    assert all(record.stream != IDENTITY_ROLE_STREAM for record in chance)
    assert sum(1 for record in chance if record.stream == "shuffle:deck") == 160
    setup = next(
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == IDENTITY_SETUP_EVENT
    )
    assert setup.payload["role_assignment"] == "explicit"


def test_dynamic_lord_skill_grant_to_nonlord_survives_identity_setup() -> None:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.identity-lord-dynamic",
            version="1",
            generals=(SunQuan, LiuBei),
        ),
        digest="a" * 64,
    )
    rules = RuleBook(registry.resolve())
    runtime, _recorder = _setup_runtime(
        rules=rules,
        generals=("孙权", "刘备", "刘备", "刘备", "刘备", "刘备", "刘备", "刘备"),
    )
    state = runtime.state

    drive(runtime, setup_identity_game(runtime, roles=ROSTER))

    initial_p1 = {grant.skill for grant in state.players[P1].skills}
    initial_p2 = {grant.skill for grant in state.players[P2].skills}
    assert JIUYUAN in initial_p1
    assert RENDE in initial_p2 and LIU_BEI_JIJIANG not in initial_p2
    existing_instances = {grant.instance for grant in state.players[P2].skills}

    granted = drive(
        runtime,
        runtime.grant_skill_effect(
            P2,
            LIU_BEI_JIJIANG,
        ),
    )

    assert granted > 0 and granted not in existing_instances
    assert state.players[P2].role == Role.LOYALIST.value
    assert [
        grant.instance for grant in state.players[P2].skills if grant.skill == LIU_BEI_JIJIANG
    ] == [granted]
    assert state.invariant_violations() == []


def test_setup_identity_rejections_leave_state_and_trace_untouched() -> None:
    def move_top_to(zone: ZoneRef) -> Callable[[GameState], None]:
        def prepare(state: GameState) -> None:
            card = state.cards_in(ZoneRef(ZoneKind.DECK))[0]
            state.move_cards((card,), zone)

        return prepare

    dirty_hand, dirty_hand_recorder = _setup_runtime(
        prepare=move_top_to(ZoneRef(ZoneKind.HAND, P4))
    )
    _reject(dirty_hand, dirty_hand_recorder, "empty hands")

    dirty_equipment, dirty_equipment_recorder = _setup_runtime(
        prepare=move_top_to(ZoneRef(ZoneKind.EQUIPMENT, P2))
    )
    _reject(dirty_equipment, dirty_equipment_recorder, "equipment, judge and removed")

    dirty_discard, dirty_discard_recorder = _setup_runtime(
        prepare=move_top_to(ZoneRef(ZoneKind.DISCARD))
    )
    _reject(dirty_discard, dirty_discard_recorder, "discard and processing")

    short, short_recorder = _setup_runtime(card_count=31)
    _reject(short, short_recorder, "at least 32")

    small, small_recorder = _setup_runtime(seats=(1, 2))
    _reject(small, small_recorder, "exactly 8 seated")

    started, started_recorder = _setup_runtime()
    started.scheduler.next_phase()
    _reject(started, started_recorder, "fresh scheduler")

    wrong_lord = dict(ROSTER)
    wrong_lord[P8], wrong_lord[P1] = wrong_lord[P1], wrong_lord[P8]
    explicit_runtime, explicit_recorder = _setup_runtime()
    _reject(
        explicit_runtime,
        explicit_recorder,
        "lord to occupy the first seat",
        roles=wrong_lord,
    )
    missing_key = dict(ROSTER)
    del missing_key[P8]
    missing_runtime, missing_recorder = _setup_runtime()
    _reject(missing_runtime, missing_recorder, "match the seated players", roles=missing_key)

    assigned_runtime, assigned_recorder = _setup_runtime()
    drive(assigned_runtime, setup_identity_game(assigned_runtime, roles=ROSTER))
    before_state = assigned_runtime.state.snapshot()
    before_records = list(assigned_recorder.records)
    with pytest.raises(IdentityContractError, match="already assigned"):
        drive(assigned_runtime, setup_identity_game(assigned_runtime))
    assert assigned_runtime.state.snapshot() == before_state
    assert assigned_recorder.records == before_records

    with pytest.raises(TypeError, match="GameRuntime"):
        drive(assigned_runtime, setup_identity_game(cast(Any, object())))


def test_setup_identity_runs_game_starting_with_lord() -> None:
    runtime, recorder = _setup_runtime(seed=7)
    outcome = drive(runtime, setup_identity_game(runtime))

    result = drive(runtime, run_game(runtime, max_phases=2))

    assert result.stop_reason == "max_phases"
    assert (result.phases_played, result.turns_started) == (2, 1)
    starts = [
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == PHASE_START_EVENT
    ]
    assert [(event.payload["player"], event.payload["phase"]) for event in starts] == [
        (int(outcome.lord), "prepare"),
        (int(outcome.lord), "judge"),
    ]
