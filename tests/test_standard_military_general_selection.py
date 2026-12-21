"""Production eight-seat identity general drafting from the selected baseline."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest

import generals as standard_generals
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import ChanceRecord, DecisionRecord, EventRecord, StateRecord
from sgs.engine.randomness import SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import GameState, PlayerState, ZoneKind, ZoneRef
from sgs.rules.identity import IdentityContractError, Role
from sgs.rules.sdk import ContentRegistry, RuleBook
from sgs.rules.standard_military import build_target_deck
from sgs.rules.standard_military.identity import (
    IDENTITY_GENERAL_DECISION_REASON,
    IDENTITY_GENERAL_STREAM,
    setup_identity_game,
)
from sgs.rules.standard_military.loop import GameLoopResult, run_game
from sgs.rules.standard_military.observation import build_production_observation
from sgs.rules.standard_military.phases import TURN_PHASES
from sgs.rules.standard_military.play import install_standard_military_session
from sgs.strategy.sdk.oracle import PolicyDecisionOracle
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, drive

PIDS = tuple(PlayerId(seat) for seat in range(1, 9))
ROSTER = {
    PlayerId(1): Role.LORD,
    PlayerId(2): Role.LOYALIST,
    PlayerId(3): Role.LOYALIST,
    PlayerId(4): Role.REBEL,
    PlayerId(5): Role.REBEL,
    PlayerId(6): Role.REBEL,
    PlayerId(7): Role.REBEL,
    PlayerId(8): Role.RENEGADE,
}
LORD_GENERAL = "standard.cao_cao"
NON_LORD_PRINTED_LORD_SKILLS = frozenset({"standard.liu_bei", "standard.sun_quan"})


def _standard_rules() -> RuleBook:
    registry = ContentRegistry()
    registry.install(standard_generals.SGS_EXTENSION, digest="b" * 64)
    return RuleBook(registry.resolve())


def _runtime(
    rules: RuleBook,
    policies: dict[PlayerId, ScriptedPolicy],
    *,
    seed: int,
) -> tuple[GameRuntime, MemoryRecorder]:
    cards = build_target_deck()
    players = tuple(
        PlayerState(PlayerId(seat), f"seat-{seat}", seat, health=4, max_health=4)
        for seat in range(1, 9)
    )
    state = GameState(cards, players)
    state.place_new_cards(tuple(card.id for card in cards), ZoneRef(ZoneKind.DECK))
    recorder = MemoryRecorder()
    runtime = GameRuntime(
        game_id="general-selection-test",
        rules_version=rules.version,
        seed=seed,
        state=state,
        scheduler=TurnScheduler(
            TURN_PHASES,
            PIDS,
            lambda player: state.players[player].alive,
        ),
        triggers=rules,
        decision_oracle=PolicyDecisionOracle(policies),
        chance_oracle=SeededChanceOracle(seed),
        recorder=recorder,
        observer=build_production_observation,
    )
    install_standard_military_session(runtime)
    return runtime, recorder


def _property(option: Any, name: str) -> Any:
    return next(
        property_view.value for property_view in option.properties if property_view.name == name
    )


def _chooser(
    *,
    selected: list[tuple[PlayerId, str]],
    observed: list[tuple[PlayerId, Observation, ChoiceView]],
    prefer_lord_general_for: set[PlayerId],
) -> Callable[[Observation, DecisionRequest, ChoiceView], Selection]:
    def choose(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        if request.context.reason != IDENTITY_GENERAL_DECISION_REASON:
            if view.kind == "optional":
                return Selection("some", items=(pick(view.children[0].options[0].handle),))
            return pick(view.options[0].handle)
        assert request.context.source_skill is None
        observed.append((request.context.player, observation, view))
        options = view.options
        if request.context.player == PlayerId(1):
            chosen = next(
                option for option in options if _property(option, "general_id") == LORD_GENERAL
            )
        elif request.context.player in prefer_lord_general_for:
            chosen = next(
                (option for option in options if _property(option, "lord_general") is True),
                options[0],
            )
        else:
            chosen = options[0]
        selected.append((request.context.player, str(_property(chosen, "general_id"))))
        return pick(chosen.handle)

    return choose


def _run_draft(
    rules: RuleBook,
    *,
    seed: int,
    prefer_lord_general_for: set[PlayerId] | None = None,
) -> tuple[GameRuntime, MemoryRecorder, Any, list[tuple[PlayerId, str]], list[Any]]:
    selected: list[tuple[PlayerId, str]] = []
    observed: list[tuple[PlayerId, Observation, ChoiceView]] = []
    chooser = _chooser(
        selected=selected,
        observed=observed,
        prefer_lord_general_for=(
            {PlayerId(2)} if prefer_lord_general_for is None else prefer_lord_general_for
        ),
    )
    runtime, recorder = _runtime(
        rules,
        {player: ScriptedPolicy(chooser) for player in PIDS},
        seed=seed,
    )
    outcome = drive(runtime, setup_identity_game(runtime, select_generals=True))
    return runtime, recorder, outcome, selected, observed


def test_standard_pool_draft_assigns_unique_generals_and_reveals_simultaneously() -> None:
    rules = _standard_rules()
    runtime, recorder, outcome, selected, observed = _run_draft(
        rules, seed=7, prefer_lord_general_for={PlayerId(2), PlayerId(3)}
    )
    state = runtime.state

    assert len(observed) == 8
    assert [player for player, _observation, _view in observed] == list(PIDS)
    lord_player, lord_observation, lord_view = observed[0]
    assert lord_player == PlayerId(1)
    assert all(view.general_id is None for view in lord_observation.players)
    assert len(lord_view.options) == 5
    assert sum(_property(option, "lord_general") is True for option in lord_view.options) == 3
    assert len({_property(option, "general_id") for option in lord_view.options}) == 5

    for _player, observation, view in observed[1:]:
        # Before the simultaneous reveal, only the already public lord choice
        # is visible; no earlier non-lord chooser leaks into a later decision.
        assert len(view.options) == 3
        assert len({_property(option, "general_id") for option in view.options}) == 3
        assert all(isinstance(_property(option, "lord_general"), bool) for option in view.options)
        by_seat = {view.id: view for view in observation.players}
        assert by_seat[PlayerId(1)].general_id == LORD_GENERAL
        assert all(
            by_seat[candidate].general_id is None for candidate in PIDS if candidate != PlayerId(1)
        )

    assert [player for player, _general in selected] == list(PIDS)
    chosen_ids = tuple(general for _player, general in selected)
    assert len(set(chosen_ids)) == 8
    assert chosen_ids[0] == LORD_GENERAL
    assert any(general in NON_LORD_PRINTED_LORD_SKILLS for general in chosen_ids[1:])
    assert outcome.generals == tuple(zip(PIDS, chosen_ids, strict=True))
    assert len(outcome.hands) == 8 and all(len(cards) == 4 for _player, cards in outcome.hands)
    assert len(state.cards_in(ZoneRef(ZoneKind.DECK))) == 161 - 32
    assert state.invariant_violations() == []

    definitions = {general.id: general for general in rules.bundle.generals}
    for seat, general_id in zip(PIDS, chosen_ids, strict=True):
        definition = definitions[general_id]
        player = state.players[seat]
        assert player.general_id == general_id
        assert (player.name, player.faction, player.gender) == (
            definition.name,
            definition.faction,
            definition.gender,
        )
        expected_health = definition.max_health + (1 if seat == PlayerId(1) else 0)
        assert (player.health, player.max_health) == (expected_health, expected_health)
        expected_skills = [
            skill
            for skill in definition.initial_skills
            if seat == PlayerId(1)
            or not any(tag.value == "lord" for tag in rules.definition(skill).tags)
        ]
        assert [grant.skill for grant in player.skills] == expected_skills

    reveal_records = [
        record
        for record in recorder.records
        if isinstance(record, StateRecord)
        and record.reason == "standard_military.identity/assign-general"
    ]
    assert len(reveal_records) == 8
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert len(decisions) == 8
    assert {record.decision_id for record in decisions} == {index + 1 for index in range(8)}
    chance = [
        record
        for record in recorder.records
        if isinstance(record, ChanceRecord) and record.stream == IDENTITY_GENERAL_STREAM
    ]
    assert len(chance) == 26
    assert {record.purpose for record in chance} == {
        "standard_military.identity/general-selection-lord",
        "standard_military.identity/general-selection-other",
    }

    revealed = build_production_observation(runtime, PlayerId(4))
    assert tuple(view.general_id for view in revealed.players) == chosen_ids
    setup_events = [
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == "identity.setup"
    ]
    assert len(setup_events) == 1
    assert setup_events[0].payload["general_selection"] is True
    assert "general_ids" not in setup_events[0].payload
    assert "roles" not in setup_events[0].payload


def test_standard_pool_draft_is_deterministic_and_enters_real_play() -> None:
    rules = _standard_rules()
    first, first_recorder, first_outcome, first_selected, _ = _run_draft(rules, seed=42)
    second, second_recorder, second_outcome, second_selected, _ = _run_draft(rules, seed=42)

    assert first_outcome == second_outcome
    assert first_selected == second_selected
    assert first.state.snapshot() == second.state.snapshot()
    assert first_recorder.records == second_recorder.records

    # Continue from the drafted opening through the shared production loop and
    # a normal subsequent decision; legal first options are always acceptable.
    result = drive(first, run_game(first, max_phases=1, max_actions=20))
    assert isinstance(result, GameLoopResult)
    assert result.stop_reason == "max_phases"
    assert first.state.turn_number >= 1
    assert first.state.invariant_violations() == []


def test_general_selection_pool_rejections_happen_before_any_mutation() -> None:
    rules = _standard_rules()
    bundle = rules.bundle
    lord_generals = [
        general
        for general in bundle.generals
        if general.id in {LORD_GENERAL, *NON_LORD_PRINTED_LORD_SKILLS}
    ]
    too_few_lords = replace(
        bundle,
        generals=tuple(general for general in bundle.generals if general.id != "standard.liu_bei"),
    )
    other_generals = [general for general in bundle.generals if general not in lord_generals][:18]
    too_small = replace(
        bundle,
        generals=(*lord_generals, *other_generals),
    )
    unsupported_faction = replace(
        bundle,
        generals=(replace(bundle.generals[0], faction="神"), *bundle.generals[1:]),
    )
    duplicate_id = replace(
        bundle,
        generals=(
            bundle.generals[0],
            replace(bundle.generals[1], id=bundle.generals[0].id),
            *bundle.generals[2:],
        ),
    )
    cases = (
        (RuleBook(too_few_lords), "at least three lord general candidates"),
        (RuleBook(too_small), "at least 22 distinct general candidates"),
        (RuleBook(unsupported_faction), "神/西 faction choice is not implemented"),
        (RuleBook(duplicate_id), "invalid or duplicate id"),
    )
    for invalid_rules, match in cases:
        runtime, recorder = _runtime(
            invalid_rules,
            {
                player: ScriptedPolicy(lambda _o, _r, _v: pytest.fail("must not decide"))
                for player in PIDS
            },
            seed=3,
        )
        before = (runtime.state.snapshot(), runtime.observer, runtime.scheduler.order)
        with pytest.raises(IdentityContractError, match=match):
            drive(runtime, setup_identity_game(runtime, select_generals=True))
        assert (runtime.state.snapshot(), runtime.observer, runtime.scheduler.order) == before
        assert recorder.records == []
