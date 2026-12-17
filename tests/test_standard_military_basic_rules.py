"""Production basic-card slice tests on real physical target-deck cards.

These are direct rule-layer tests of ``BasicCardRules``. They do not invoke
``BasicUsePrototype``, do not claim a frozen S0 contract and do not change the
admission ledger or coverage count.
"""

from __future__ import annotations

from collections import defaultdict, deque
from typing import Any

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import EventRecord
from sgs.engine.randomness import SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import GameState, PlayerState, SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import CardOperation, DamageNature, RuleViolation
from sgs.rules.sdk import ContentRegistry, RuleBook
from sgs.rules.standard_military import build_target_deck
from sgs.rules.standard_military.basic import (
    EVADE,
    FIRE_SLASH,
    PEACH,
    SLASH,
    THUNDER_SLASH,
    WINE,
    BasicCardRules,
    BasicRuleViolation,
    BasicUseStatus,
    seat_distance,
)
from sgs.simulation.runner import build_observation
from sgs.strategy.sdk.oracle import PolicyDecisionOracle
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, drive, enter_play, first_option

P1, P2, P3, P4 = PlayerId(1), PlayerId(2), PlayerId(3), PlayerId(4)


def _decline(
    _observation: Observation, _request: DecisionRequest, _choice: ChoiceView
) -> Selection:
    return Selection("none")


def _accept_first(
    _observation: Observation, _request: DecisionRequest, choice: ChoiceView
) -> Selection:
    if choice.kind == "optional":
        child = choice.children[0]
        return Selection("some", items=(pick(child.options[0].handle),))
    return first_option(choice)


def _runtime(
    hands: dict[int, tuple[str, ...]],
    *,
    policies: dict[PlayerId, ScriptedPolicy] | None = None,
    seats: tuple[int, ...] = (1, 2),
) -> tuple[GameRuntime, BasicCardRules, MemoryRecorder, dict[int, list[CardId]]]:
    cards = build_target_deck()
    available: dict[str, deque[CardId]] = defaultdict(deque)
    for card in cards:
        available[card.name].append(card.id)
    hand_ids: dict[int, list[CardId]] = {}
    chosen: set[CardId] = set()
    for raw_player, names in hands.items():
        picked: list[CardId] = []
        for name in names:
            assert available[name], f"target deck has no remaining {name}"
            card_id = available[name].popleft()
            picked.append(card_id)
            chosen.add(card_id)
        hand_ids[raw_player] = picked
    players = tuple(
        PlayerState(PlayerId(seat), f"seat-{seat}", seat, health=4, max_health=4) for seat in seats
    )
    state = GameState(cards, players)
    state.place_new_cards(
        tuple(card.id for card in cards if card.id not in chosen), ZoneRef(ZoneKind.DECK)
    )
    for raw_player, ids in hand_ids.items():
        state.place_new_cards(tuple(ids), ZoneRef(ZoneKind.HAND, PlayerId(raw_player)))
    empty_rules = RuleBook(ContentRegistry().resolve())
    recorder = MemoryRecorder()
    selected_policies: dict[PlayerId, Any] = {
        player.id: ScriptedPolicy(_accept_first) for player in players
    }
    if policies is not None:
        selected_policies.update(policies)
    runtime = GameRuntime(
        game_id="formal-basic-rules-test",
        rules_version="basic-slice-not-admitted",
        seed=13,
        state=state,
        scheduler=TurnScheduler(
            ("play",), tuple(player.id for player in players), lambda who: state.players[who].alive
        ),
        triggers=empty_rules,
        decision_oracle=PolicyDecisionOracle(selected_policies),
        chance_oracle=SeededChanceOracle(13),
        recorder=recorder,
        observer=build_observation,
    )
    return runtime, BasicCardRules(runtime), recorder, hand_ids


def _events(recorder: MemoryRecorder) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


@pytest.mark.parametrize(
    ("face", "nature"),
    [
        (SLASH, DamageNature.NORMAL),
        (FIRE_SLASH, DamageNature.FIRE),
        (THUNDER_SLASH, DamageNature.THUNDER),
    ],
)
def test_physical_slash_faces_commit_once_and_request_typed_base_damage(
    face: str, nature: DamageNature
) -> None:
    runtime, rules, recorder, ids = _runtime({1: (face, PEACH), 2: ()})
    state = runtime.state
    enter_play(runtime, 1, 1)
    slash = ids[1][0]

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert (outcome.user, outcome.targets) == (P1, (P2,))
    assert outcome.committed.logical.name == face
    assert outcome.committed.logical.operation is CardOperation.USE
    assert outcome.committed.logical.materials == (slash,)
    assert not outcome.committed.logical.virtual
    assert outcome.response is None and outcome.wine_bonus == 0
    damage = outcome.damage
    assert damage is not None
    assert (damage.requested, damage.dealt, damage.nature) == (1, 1, nature)
    assert (damage.hp_before, damage.hp_after_application, damage.hp_after_resolution) == (4, 3, 3)
    assert damage.dying is None and damage.target_alive
    assert state.hand(P1) == (ids[1][1],)
    assert state.hand(P2) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (slash,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []

    events = _events(recorder)
    commit = next(event for event in events if event.timing == "card_committed")
    assert commit.id == outcome.committed.event_id
    assert commit.actor == P1 and commit.source_card == slash
    assert commit.payload == {
        "player": 1,
        "name": face,
        "operation": "use",
        "materials": [int(slash)],
        "virtual": False,
        "source_instance": None,
    }
    assert all("prototype" not in (event.summary or "").lower() for event in events)


def test_successful_evade_is_a_separate_physical_play_and_prevents_damage() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH,), 2: (EVADE, EVADE)})
    state = runtime.state
    enter_play(runtime, 1, 1)
    slash = ids[1][0]
    played, retained = ids[2]

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.EVADED
    assert outcome.damage is None and outcome.recovery is None
    assert outcome.response is not None
    assert outcome.response.logical.operation is CardOperation.PLAY
    assert outcome.response.logical.name == EVADE
    assert outcome.response.logical.materials == (played,)
    assert not outcome.response.logical.virtual
    assert state.hand(P2) == (retained,)
    assert (state.players[P1].health, state.players[P2].health) == (4, 4)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (played, slash)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    commits = [event for event in _events(recorder) if event.timing == "card_committed"]
    assert [
        (event.actor, event.payload["operation"], event.payload["name"]) for event in commits
    ] == [
        (P1, "use", SLASH),
        (P2, "play", EVADE),
    ]
    assert all(event.source_skill is None for event in commits)
    assert state.invariant_violations() == []


def test_declining_actual_evade_retains_hand_and_suffers_damage() -> None:
    runtime, rules, _recorder, ids = _runtime(
        {1: (SLASH,), 2: (EVADE,)},
        policies={P2: ScriptedPolicy(_decline)},
    )
    state = runtime.state
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, ids[1][0], P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.response is None and outcome.damage is not None
    assert outcome.damage.dealt == 1
    assert state.hand(P2) == (ids[2][0],)
    assert state.players[P2].health == 3
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (ids[1][0],)


def test_target_without_evade_gets_no_decision_and_base_distance_uses_living_circle() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH,), 2: (), 3: (), 4: ()}, seats=(1, 2, 3, 4))
    state = runtime.state
    enter_play(runtime, 1, 1)
    assert seat_distance(state, P1, P2) == 1
    assert seat_distance(state, P1, P3) == 2
    assert seat_distance(state, P1, P4) == 1
    before = state.snapshot()
    initial_records = len(recorder.records)
    with pytest.raises(BasicRuleViolation, match="base attack range one"):
        drive(runtime, rules.use_slash(P1, ids[1][0], P3))
    assert state.snapshot() == before and len(recorder.records) == initial_records

    state.players[P2].alive = False
    assert seat_distance(state, P1, P3) == 1
    outcome = drive(runtime, rules.use_slash(P1, ids[1][0], P3))
    assert outcome.status is BasicUseStatus.DAMAGED and outcome.damage is not None
    assert outcome.damage.target_alive
    assert state.players[P3].health == 3
    assert not any(event.timing.startswith("decision") for event in _events(recorder))
    assert state.invariant_violations() == []


def test_all_slash_faces_share_turn_limit_which_expires_on_next_turn() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH, FIRE_SLASH, THUNDER_SLASH), 2: ()})
    state = runtime.state
    enter_play(runtime, 1, 1)
    first, second, third = ids[1]

    first_outcome = drive(runtime, rules.use_slash(P1, first, P2))
    assert first_outcome.damage is not None and state.players[P2].health == 3

    before = state.snapshot()
    initial_records = len(recorder.records)
    with pytest.raises(BasicRuleViolation, match="already used a Slash this turn"):
        drive(runtime, rules.use_slash(P1, second, P2))
    assert state.snapshot() == before and len(recorder.records) == initial_records

    enter_play(runtime, 1, 2)
    second_outcome = drive(runtime, rules.use_slash(P1, second, P2))
    assert second_outcome.status is BasicUseStatus.DAMAGED and second_outcome.damage is not None
    assert second_outcome.damage.nature is DamageNature.FIRE
    assert second_outcome.damage.health_after == 2
    with pytest.raises(BasicRuleViolation, match="already used a Slash this turn"):
        drive(runtime, rules.use_slash(P1, third, P2))
    assert state.hand(P1) == (third,)


def test_wine_once_per_turn_adds_one_base_damage_to_next_slash() -> None:
    runtime, rules, recorder, ids = _runtime({1: (WINE, SLASH, WINE), 2: ()})
    state = runtime.state
    enter_play(runtime, 1, 1)
    wine, slash, second_wine = ids[1]

    armed = drive(runtime, rules.use_wine(P1, wine))
    assert armed.status is BasicUseStatus.WINE_ARMED
    assert (
        armed.committed.logical.name == WINE
        and armed.committed.logical.operation is CardOperation.USE
    )
    assert armed.targets == (P1,) and armed.wine_bonus == 1
    assert state.hand(P1) == (slash, second_wine)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (wine,)

    hit = drive(runtime, rules.use_slash(P1, slash, P2))
    assert hit.status is BasicUseStatus.DAMAGED and hit.damage is not None
    assert hit.wine_bonus == 1
    assert (
        hit.damage.requested,
        hit.damage.dealt,
        hit.damage.hp_before,
        hit.damage.health_after,
    ) == (
        2,
        2,
        4,
        2,
    )
    assert hit.damage.nature is DamageNature.NORMAL and hit.damage.dying is None
    assert state.hand(P1) == (second_wine,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (wine, slash)

    before = state.snapshot()
    initial_records = len(recorder.records)
    with pytest.raises(BasicRuleViolation, match="already used Wine method 1 this turn"):
        drive(runtime, rules.use_wine(P1, second_wine))
    assert state.snapshot() == before and len(recorder.records) == initial_records
    assert state.invariant_violations() == []


def test_wine_bonus_is_consumed_by_an_evaded_slash() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (WINE, SLASH, SLASH), 2: (EVADE,)})
    state = runtime.state
    enter_play(runtime, 1, 1)
    wine, first_slash, second_slash = ids[1]

    assert drive(runtime, rules.use_wine(P1, wine)).status is BasicUseStatus.WINE_ARMED
    evaded = drive(runtime, rules.use_slash(P1, first_slash, P2))
    assert evaded.status is BasicUseStatus.EVADED
    assert evaded.damage is None and evaded.wine_bonus == 1
    assert (state.players[P1].health, state.players[P2].health) == (4, 4)

    # Next turn the Slash limit resets, but the consumed Wine cannot add again.
    enter_play(runtime, 1, 2)
    hit = drive(runtime, rules.use_slash(P1, second_slash, P2))
    assert hit.status is BasicUseStatus.DAMAGED and hit.damage is not None
    assert (hit.wine_bonus, hit.damage.requested, hit.damage.dealt) == (0, 1, 1)
    assert state.players[P2].health == 3


def test_unused_wine_bonus_expires_on_next_turn() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (WINE, SLASH), 2: ()})
    enter_play(runtime, 1, 1)
    wine, slash = ids[1]
    assert drive(runtime, rules.use_wine(P1, wine)).status is BasicUseStatus.WINE_ARMED
    enter_play(runtime, 1, 2)
    outcome = drive(runtime, rules.use_slash(P1, slash, P2))
    assert outcome.status is BasicUseStatus.DAMAGED and outcome.damage is not None
    assert (outcome.wine_bonus, outcome.damage.requested, outcome.damage.dealt) == (0, 1, 1)
    assert runtime.state.players[P2].health == 3


def test_peach_recovers_one_for_wounded_user_only_and_full_health_rejects_without_change() -> None:
    runtime, rules, recorder, ids = _runtime({1: (PEACH, PEACH), 2: ()})
    state = runtime.state
    state.players[P1].health = 2
    enter_play(runtime, 1, 1)
    first, second = ids[1]

    healed = drive(runtime, rules.use_peach(P1, first))
    assert healed.status is BasicUseStatus.RECOVERED
    assert healed.committed.logical.name == PEACH
    assert healed.recovery is not None
    assert (
        healed.recovery.requested,
        healed.recovery.health_before,
        healed.recovery.health_after,
        healed.recovery.recovered,
    ) == (
        1,
        2,
        3,
        1,
    )
    assert healed.targets == (P1,) and healed.damage is None
    assert state.hand(P1) == (second,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (first,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert any(event.timing == "healed" for event in _events(recorder))

    state.players[P1].health = state.players[P1].max_health
    before = state.snapshot()
    initial_records = len(recorder.records)
    with pytest.raises(BasicRuleViolation, match="wounded user"):
        drive(runtime, rules.use_peach(P1, second))
    assert state.snapshot() == before and len(recorder.records) == initial_records


@pytest.mark.parametrize(
    ("method", "message"),
    [
        ("wrong-phase", "own entered play phase"),
        ("wrong-player", "own entered play phase"),
        ("wrong-hand", "not in the user's hand"),
        ("wrong-face", "does not accept the physical card face"),
        ("lethal", "nonlethal basic slice"),
        ("self-target", "another living player"),
    ],
)
def test_illegal_basic_uses_are_rejected_before_movement_and_leave_no_records(
    method: str, message: str
) -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH, WINE, PEACH), 2: (SLASH,)})
    state = runtime.state
    enter_play(runtime, 1, 1)
    slash, _wine, peach = ids[1]
    if method == "wrong-phase":
        enter_play(runtime, 1, 1)
        state.current_phase = "discard"
        program = rules.use_slash(P1, slash, P2)
    elif method == "wrong-player":
        program = rules.use_wine(P2, ids[2][0])
    elif method == "wrong-hand":
        program = rules.use_slash(P1, ids[2][0], P2)
    elif method == "wrong-face":
        program = rules.use_slash(P1, peach, P2)
    elif method == "lethal":
        state.players[P2].health = 1
        program = rules.use_slash(P1, slash, P2)
    else:
        program = rules.use_slash(P1, slash, P1)
    before = state.snapshot()
    initial_records = len(recorder.records)
    with pytest.raises(BasicRuleViolation, match=message):
        drive(runtime, program)
    assert state.snapshot() == before and len(recorder.records) == initial_records


def test_unsupported_table_features_fail_closed_before_any_use() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH, SLASH), 2: (EVADE,)})
    state = runtime.state
    enter_play(runtime, 1, 1)
    slash, spare = ids[1]
    state.move_cards((spare,), ZoneRef(ZoneKind.EQUIPMENT, P1))
    before = state.snapshot()
    initial_records = len(recorder.records)
    with pytest.raises(BasicRuleViolation, match="does not implement equipment"):
        drive(runtime, rules.use_slash(P1, slash, P2))
    assert state.snapshot() == before and len(recorder.records) == initial_records

    state.move_cards((spare,), ZoneRef(ZoneKind.HAND, P1))
    state.players[P1].skills.append(SkillGrant(1, SkillId("standard.wusheng")))
    before_skill = state.snapshot()
    initial_skill_records = len(recorder.records)
    with pytest.raises(BasicRuleViolation, match="does not execute granted skills"):
        drive(runtime, rules.use_slash(P1, slash, P2))
    assert state.snapshot() == before_skill and len(recorder.records) == initial_skill_records

    state.players[P1].skills.clear()
    state.move_cards((slash,), ZoneRef(ZoneKind.PROCESSING))
    before_pending = state.snapshot()
    initial_pending_records = len(recorder.records)
    with pytest.raises(BasicRuleViolation, match="processing is not empty"):
        drive(runtime, rules.use_slash(P1, spare, P2))
    assert state.snapshot() == before_pending and len(recorder.records) == initial_pending_records

    assert isinstance(BasicRuleViolation("x"), RuleViolation)
