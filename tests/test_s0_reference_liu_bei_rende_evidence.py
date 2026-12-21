"""Independent full-duty evidence for standard/標 刘备 仁德 and hand transfer.

Source: bahamut-2018.3-16 sn=125 standard/標 刘备's 仁德 ("during play you may
give at least one hand card to another character; if the number of hand cards
given to other characters because of this skill during this phase becomes
greater than one while it was less than two before this activation, you
recover one health"), read with sn=117's atomic give movement and sn=112's
per-phase rules. The oracle derives hand movement, phase-reset, threshold
recovery and refusal boundaries without consulting production code.
"""

from __future__ import annotations

from dataclasses import dataclass, fields, replace
from typing import Any

import pytest

from generals.liu_bei import JIJIANG, RENDE, LiuBei
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import EventRecord, InvocationRecord
from sgs.effects import StopExecution
from sgs.engine.randomness import SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import GameState, PlayerState, SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import RuleContext, RuleViolation
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military import build_target_deck
from sgs.rules.standard_military.actions import (
    UseActive,
    execute_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.play import ClosedPlayRules, install_standard_military_session
from sgs.simulation.runner import build_observation
from sgs.strategy.sdk.oracle import PolicyDecisionOracle
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, drive, enter_play

P1, P2, P3, P4 = PlayerId(1), PlayerId(2), PlayerId(3), PlayerId(4)
DISCARD = ZoneRef(ZoneKind.DISCARD)
HAND_P1 = ZoneRef(ZoneKind.HAND, P1)
HAND_P2 = ZoneRef(ZoneKind.HAND, P2)


def _book() -> RuleBook:
    registry = ContentRegistry()
    package = ExtensionPackage.from_generals(
        name="test.s0-liu-bei-rende-evidence",
        version="1",
        generals=(LiuBei,),
    )
    registry.install(package, digest="e" * 64)
    return RuleBook(registry.resolve())


class _ControllerPolicy:
    def __init__(self) -> None:
        self.plan: tuple[tuple[int, ...], str] | None = None
        self.calls: list[tuple[int, str, str, tuple[str, ...]]] = []

    def __call__(
        self,
        _observation: Observation,
        request: DecisionRequest,
        choice: ChoiceView,
    ) -> Selection:
        assert self.plan is not None, "unexpected decision without a queued 仁德 plan"
        card_indices, recipient = self.plan
        if choice.kind == "subset":
            self.calls.append(
                (
                    int(request.context.player),
                    request.context.reason,
                    choice.kind,
                    tuple(option.label for option in choice.options),
                )
            )
            if request.context.reason.endswith("/recipient"):
                selected = next(
                    (
                        index
                        for index, option in enumerate(choice.options)
                        if option.label == recipient
                    ),
                    None,
                )
                if selected is None:
                    return Selection("list")
                return Selection(
                    "list",
                    items=(pick(choice.options[selected].handle),),
                )
            return Selection(
                "list",
                items=tuple(pick(choice.options[index].handle) for index in card_indices),
            )
        raise AssertionError(choice)


@dataclass
class _Harness:
    runtime: GameRuntime
    rules: ClosedPlayRules
    recorder: MemoryRecorder
    controller: _ControllerPolicy
    hand_ids: dict[int, list[CardId]]


def _runtime(
    *,
    hand: tuple[str, ...],
    health: int = 2,
    dead: tuple[PlayerId, ...] = (),
) -> _Harness:
    cards = build_target_deck()
    used: set[CardId] = set()
    picked: list[CardId] = []
    for name in hand:
        card = next(item for item in cards if item.id not in used and item.name == name)
        used.add(card.id)
        picked.append(card.id)
    players: list[PlayerState] = []
    for seat in (1, 2, 3, 4):
        player_id = PlayerId(seat)
        players.append(
            PlayerState(
                player_id,
                f"seat-{seat}",
                seat,
                health=health if seat == 1 else 4,
                max_health=4,
                faction="蜀" if seat in (1, 3) else "群",
                alive=player_id not in dead,
                skills=[SkillGrant(1, RENDE)] if seat == 1 else [],
            )
        )
    state = GameState(cards, tuple(players))
    state.place_new_cards(
        tuple(card.id for card in cards if card.id not in used),
        ZoneRef(ZoneKind.DECK),
    )
    state.place_new_cards(tuple(picked), HAND_P1)
    recorder = MemoryRecorder()
    controller = _ControllerPolicy()
    policy = ScriptedPolicy(controller)
    runtime = GameRuntime(
        game_id="s0-liu-bei-rende-evidence",
        rules_version="s0-liu-bei-rende-evidence-not-admitted",
        seed=91,
        state=state,
        scheduler=TurnScheduler(
            ("play",),
            (P1, P2, P3, P4),
            lambda player: state.players[player].alive,
        ),
        triggers=_book(),
        decision_oracle=PolicyDecisionOracle({player: policy for player in (P1, P2, P3, P4)}),
        chance_oracle=SeededChanceOracle(91),
        recorder=recorder,
        observer=build_observation,
    )
    install_standard_military_session(runtime)
    rules = ClosedPlayRules(runtime)
    return _Harness(runtime, rules, recorder, controller, {1: picked})


def _rende_action(rules: ClosedPlayRules) -> UseActive:
    actions = tuple(
        action
        for action in generate_play_actions(rules, P1).iter_actions()
        if isinstance(action, UseActive) and action.skill == RENDE
    )
    assert len(actions) == 1
    return actions[0]


def _give(
    harness: _Harness,
    *,
    indices: tuple[int, ...],
    recipient: str,
) -> None:
    action = _rende_action(harness.rules)
    harness.controller.plan = (indices, recipient)
    drive(harness.runtime, execute_play_action(harness.rules, P1, action))


@dataclass(frozen=True, slots=True)
class RendeObservation:
    scenario: str
    health: int
    hand_names_by_player: tuple[tuple[int, tuple[str, ...]], ...]
    recipient_options: tuple[tuple[str, ...], ...]
    move_batch_sizes: tuple[int, ...]
    move_actors: tuple[int, ...]
    move_source_skills: tuple[str, ...]
    invocation_statuses: tuple[str, ...]
    healed: tuple[tuple[int, int, int], ...]
    remaining_rende_offers: int


def _observe(
    scenario: str,
    *,
    hand: tuple[str, ...],
    health: int,
    steps: tuple[tuple[tuple[int, ...], str, bool], ...],
    dead: tuple[PlayerId, ...] = (),
) -> RendeObservation:
    harness = _runtime(hand=hand, health=health, dead=dead)
    enter_play(harness.runtime, 1, 1)
    recipient_options: list[tuple[str, ...]] = []
    for indices, recipient, new_phase in steps:
        if new_phase:
            enter_play(harness.runtime, 1, 1)
        _give(harness, indices=indices, recipient=recipient)
        recipient_options.append(harness.controller.calls[-1][3])
    state = harness.runtime.state
    records = harness.recorder.records
    move_records = [
        record
        for record in records
        if isinstance(record, EventRecord)
        and record.timing == "cards_moved"
        and record.source_skill == RENDE
    ]
    healed = tuple(
        (
            int(record.payload["before"]),
            int(record.payload["after"]),
            int(record.payload["recovered"]),
        )
        for record in records
        if isinstance(record, EventRecord) and record.timing == "healed"
    )
    invocations = tuple(
        record.status
        for record in records
        if isinstance(record, InvocationRecord) and record.skill == RENDE
    )
    remaining = sum(
        1
        for action in generate_play_actions(harness.rules, P1).iter_actions()
        if isinstance(action, UseActive) and action.skill == RENDE
    )
    return RendeObservation(
        scenario=scenario,
        health=state.players[P1].health,
        hand_names_by_player=tuple(
            (
                int(player),
                tuple(sorted(state.cards[card].name for card in state.hand(player))),
            )
            for player in (P1, P2, P3, P4)
        ),
        recipient_options=tuple(recipient_options),
        move_batch_sizes=tuple(len(record.payload["moves"]) for record in move_records),
        move_actors=tuple(int(record.actor) for record in move_records if record.actor is not None),
        move_source_skills=tuple(str(record.source_skill) for record in move_records),
        invocation_statuses=invocations,
        healed=healed,
        remaining_rende_offers=remaining,
    )


def _observe_named(scenario: str) -> RendeObservation:
    if scenario == "two_in_one_activation":
        return _observe(
            scenario,
            hand=("桃", "闪"),
            health=2,
            steps=(((0, 1), "seat-2", False),),
        )
    if scenario == "stepwise_first_crossing":
        return _observe(
            scenario,
            hand=("桃", "闪", "杀"),
            health=2,
            steps=(
                ((0,), "seat-2", False),
                ((0,), "seat-3", False),
                ((0,), "seat-2", False),
            ),
            dead=(P4,),
        )
    if scenario == "new_phase_resets_count":
        return _observe(
            scenario,
            hand=("桃", "闪", "杀", "无中生有"),
            health=2,
            steps=(
                ((0,), "seat-2", False),
                ((0,), "seat-2", False),
                ((0, 1), "seat-3", True),
            ),
        )
    raise AssertionError(scenario)


EXPECTED: dict[str, RendeObservation] = {
    "two_in_one_activation": RendeObservation(
        "two_in_one_activation",
        3,
        ((1, ()), (2, ("桃", "闪")), (3, ()), (4, ())),
        (("seat-2", "seat-3", "seat-4"),),
        (2,),
        (1,),
        ("standard.rende",),
        ("committed", "started", "completed"),
        ((2, 3, 1),),
        0,
    ),
    "stepwise_first_crossing": RendeObservation(
        "stepwise_first_crossing",
        3,
        ((1, ()), (2, ("杀", "桃")), (3, ("闪",)), (4, ())),
        (
            ("seat-2", "seat-3"),
            ("seat-2", "seat-3"),
            ("seat-2", "seat-3"),
        ),
        (1, 1, 1),
        (1, 1, 1),
        ("standard.rende", "standard.rende", "standard.rende"),
        (
            "committed",
            "started",
            "completed",
            "committed",
            "started",
            "completed",
            "committed",
            "started",
            "completed",
        ),
        ((2, 3, 1),),
        0,
    ),
    "new_phase_resets_count": RendeObservation(
        "new_phase_resets_count",
        4,
        ((1, ()), (2, ("桃", "闪")), (3, ("无中生有", "杀")), (4, ())),
        (
            ("seat-2", "seat-3", "seat-4"),
            ("seat-2", "seat-3", "seat-4"),
            ("seat-2", "seat-3", "seat-4"),
        ),
        (1, 1, 2),
        (1, 1, 1),
        ("standard.rende", "standard.rende", "standard.rende"),
        (
            "committed",
            "started",
            "completed",
            "committed",
            "started",
            "completed",
            "committed",
            "started",
            "completed",
        ),
        ((2, 3, 1), (3, 4, 1)),
        0,
    ),
}


def _violations(actual: RendeObservation, expected: RendeObservation) -> set[str]:
    return {
        field.name.upper()
        for field in fields(RendeObservation)
        if getattr(actual, field.name) != getattr(expected, field.name)
    }


def test_rende_production_scenarios_match_independent_source_oracle() -> None:
    for scenario, expected in EXPECTED.items():
        actual = _observe_named(scenario)
        assert _violations(actual, expected) == set(), scenario


def _mutate(value: Any) -> Any:
    if isinstance(value, bool):
        return not value
    if isinstance(value, int):
        return value + 1
    if isinstance(value, str):
        return value + "-mutated"
    if isinstance(value, tuple):
        return (*value, ("MUTATED",))
    return "MUTATED"


def test_rende_oracle_rejects_counterfactual_mutations() -> None:
    for scenario, expected in EXPECTED.items():
        actual = _observe_named(scenario)
        for field in fields(RendeObservation):
            if field.name == "scenario":
                continue
            mutated = replace(expected, **{field.name: _mutate(getattr(expected, field.name))})
            assert field.name.upper() in _violations(actual, mutated), (
                scenario,
                field.name,
            )


def test_rende_full_health_crossing_is_not_retroactively_healed() -> None:
    harness = _runtime(hand=("桃", "闪", "杀"), health=4)
    enter_play(harness.runtime, 1, 1)
    _give(harness, indices=(0,), recipient="seat-2")
    _give(harness, indices=(0,), recipient="seat-2")
    assert harness.runtime.state.players[P1].health == 4
    drive(
        harness.runtime,
        harness.rules.context.resolve_damage(P2, P1, 1),
    )
    assert harness.runtime.state.players[P1].health == 3
    _give(harness, indices=(0,), recipient="seat-2")
    assert harness.runtime.state.players[P1].health == 3
    assert not any(
        isinstance(record, EventRecord) and record.timing == "healed"
        for record in harness.recorder.records
    )


def test_rende_omitted_without_other_living_recipient_and_self_excluded() -> None:
    harness = _runtime(
        hand=("桃",),
        health=2,
        dead=(P2, P3, P4),
    )
    enter_play(harness.runtime, 1, 1)
    assert not any(
        isinstance(action, UseActive) and action.skill == RENDE
        for action in generate_play_actions(harness.rules, P1).iter_actions()
    )

    harness2 = _runtime(hand=("桃",), health=2)
    enter_play(harness2.runtime, 1, 1)
    _give(harness2, indices=(0,), recipient="seat-2")
    options = harness2.controller.calls[-1][3]
    assert "seat-1" not in options
    assert options == ("seat-2", "seat-3", "seat-4")


def test_give_hand_cards_action_revalidates_ownership_recipient_and_terminal() -> None:
    harness = _runtime(hand=("桃", "闪"), health=2)
    card = harness.hand_ids[1][0]
    context = RuleContext(harness.runtime)
    with pytest.raises(ValueError, match="distinct recipient"):
        context.give_hand_cards(P1, P1, (card,), reason="test self give")
    with pytest.raises(ValueError, match="same card twice"):
        context.give_hand_cards(P1, P2, (card, card), reason="test duplicate give")

    stale = context.give_hand_cards(P1, P2, (card,), reason="test stale give")
    assert stale.available()
    assert "card_ids" not in repr(stale.describe())
    assert "card_count" in repr(stale.describe())
    harness.runtime.state.move_cards((card,), DISCARD)
    before = harness.runtime.state.snapshot()
    with pytest.raises(RuleViolation, match="no longer in the actor's hand"):
        drive(harness.runtime, stale)
    assert harness.runtime.state.snapshot() == before
    assert harness.runtime.state.hand(P2) == ()

    dead_target = context.give_hand_cards(
        P1,
        P4,
        (harness.hand_ids[1][1],),
        reason="test dead recipient",
    )
    harness.runtime.state.players[P4].alive = False
    with pytest.raises(RuleViolation, match="living recipient"):
        drive(harness.runtime, dead_target)
    assert harness.runtime.state.location_of(harness.hand_ids[1][1]) == HAND_P1

    terminal_action = context.give_hand_cards(
        P1,
        P2,
        (harness.hand_ids[1][1],),
        reason="test closed settlement",
    )
    with pytest.raises(StopExecution):
        harness.runtime.terminate(object())
    assert not terminal_action.available()
    with pytest.raises(RuleViolation, match="closed after game termination"):
        drive(harness.runtime, terminal_action)
    assert harness.runtime.state.location_of(harness.hand_ids[1][1]) == HAND_P1


def test_liubei_compiles_complete_rende_and_jijiang_definition() -> None:
    compiled = LiuBei.compile()
    definition = compiled.definition
    assert (
        definition.id,
        definition.name,
        definition.faction,
        definition.gender,
        definition.max_health,
    ) == ("standard.liu_bei", "刘备", "蜀", "male", 4)
    assert definition.skills == (RENDE, JIJIANG)
    assert definition.initial_skills == (RENDE, JIJIANG)
    assert compiled.skills[0].display_name == "仁德"
    assert compiled.skills[0].active is not None
    assert callable(compiled.skills[0].active.enumerate)
    assert compiled.skills[1].display_name == "激将"
    assert compiled.skills[1].active is not None
    assert len(compiled.skills[1].response_assists) == 1
