"""Independent evidence for production turn/phase boundaries and early departure.

The expectations distinguish the selected historical turn-flow structure from
implementation details: six phases keep their order; a skipped phase has no
body or start/end boundary; a departed current character's unfinished event
finishes, the turn reaches its turn-end boundary (with living roles still
eligible for turn-end skills), and only then may the next character's turn
begin. The full pre-turn-end sub-windows are outside this narrow evidence.
"""

from __future__ import annotations

import ast
import importlib
import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, cast

from experiments.original_designs.guo_jia import SHENG_LUN, YI_JI
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import EventRecord, InvocationRecord
from sgs.engine.events import GameEvent, TriggerInvocation, TriggerSource
from sgs.engine.runtime import GameRuntime
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import GameState
from sgs.experiment import evaluate_admission, load_candidate_catalog, load_ledger
from sgs.rules.authoring import (
    PHASE_START,
    TURN_END,
    BoundPlayer,
    General,
    Skill,
)
from sgs.rules.sdk import (
    ContentRegistry,
    ExtensionPackage,
    RuleBook,
)
from sgs.rules.sdk.loader import ExtensionLoader
from sgs.rules.standard_military.loop import (
    PHASE_END_EVENT,
    PHASE_SKIPPED_EVENT,
    PHASE_START_EVENT,
    TURN_END_EVENT,
    run_game,
)
from sgs.rules.standard_military.observation import build_production_observation
from sgs.rules.standard_military.phases import TURN_PHASES
from tests.helpers import ScriptedPolicy, drive
from tests.test_standard_military_basic_rules import _runtime
from tests.test_standard_military_identity_rules import (
    P1,
    P4,
    P5,
    _identity_runtime,
)

ROOT = Path(__file__).resolve().parents[1]
GUO_JIA_SOURCE = ROOT / "experiments" / "original_designs" / "guo_jia.py"
S0 = ROOT / "rulesets" / "standard-military" / "s0"
REVIEW_MAP = S0 / "review-map.candidate.json"
P2 = PlayerId(2)
P3 = PlayerId(3)
P6 = PlayerId(6)
P7 = PlayerId(7)
P8 = PlayerId(8)

EARLY_DEPARTURE = SkillId("test.s0-turn-phase-evidence.early-departure")
TURN_END_OBSERVER = SkillId("test.s0-turn-phase-evidence.turn-end-observer")


@dataclass(frozen=True, slots=True)
class TurnBoundary:
    timing: str
    player: int
    turn: int
    phase: str
    ended_early: bool | None


@dataclass(frozen=True, slots=True)
class TurnBoundaryObservation:
    boundaries: tuple[TurnBoundary, ...]
    observer_turns: tuple[int, ...]
    outer_completed_before_turn_end: bool


def _boundaries(recorder: Any) -> tuple[TurnBoundary, ...]:
    result: list[TurnBoundary] = []
    for record in recorder.records:
        if not isinstance(record, EventRecord):
            continue
        if record.timing not in {PHASE_START_EVENT, PHASE_END_EVENT, TURN_END_EVENT}:
            continue
        assert record.actor is not None
        payload = record.payload
        result.append(
            TurnBoundary(
                timing=record.timing,
                player=int(record.actor),
                turn=int(payload["turn"]),
                phase=str(payload["phase"]),
                ended_early=(
                    bool(payload["ended_early"]) if record.timing == TURN_END_EVENT else None
                ),
            )
        )
    return tuple(result)


def _living_turn_violations(
    observation: TurnBoundaryObservation,
    *,
    player: int,
    turn: int,
    phases: tuple[str, ...],
) -> set[str]:
    expected: list[TurnBoundary] = []
    for phase in phases:
        expected.append(TurnBoundary(PHASE_START_EVENT, player, turn, phase, None))
        expected.append(TurnBoundary(PHASE_END_EVENT, player, turn, phase, None))
    expected.append(TurnBoundary(TURN_END_EVENT, player, turn, phases[-1], False))
    return set() if observation.boundaries == tuple(expected) else {"TP1"}


def _early_departure_violations(
    observation: TurnBoundaryObservation,
    *,
    departed: int,
    next_player: int,
    departed_turn: int = 1,
    death_phase: str = "prepare",
) -> set[str]:
    violations: set[str] = set()
    turn_ends = [
        (index, boundary)
        for index, boundary in enumerate(observation.boundaries)
        if boundary.timing == TURN_END_EVENT and boundary.turn == departed_turn
    ]
    if len(turn_ends) != 1:
        return {"TP2", "TP3"}
    end_index, turn_end = turn_ends[0]
    if turn_end.player != departed or turn_end.phase != death_phase or not turn_end.ended_early:
        violations.add("TP2")
    departed_boundaries = [
        boundary
        for boundary in observation.boundaries
        if boundary.player == departed and boundary.turn == departed_turn
    ]
    if departed_boundaries != [
        TurnBoundary(PHASE_START_EVENT, departed, departed_turn, death_phase, None),
        turn_end,
    ]:
        violations.add("TP2")
    next_start = next(
        (
            index
            for index, boundary in enumerate(observation.boundaries)
            if boundary.timing == PHASE_START_EVENT
            and boundary.player == next_player
            and boundary.turn > departed_turn
        ),
        None,
    )
    if next_start is not None and next_start < end_index:
        violations.add("TP2")
    if departed_turn not in observation.observer_turns:
        violations.add("TP3")
    if not observation.outer_completed_before_turn_end:
        violations.add("TP3")
    return violations


def _skipped_turn_violations(
    observation: TurnBoundaryObservation,
    *,
    skipped_phase: str,
    player: int = 1,
    skipped_turn: int = 1,
) -> set[str]:
    # The skipped phase may not contribute start/end boundaries, but the turn
    # still ends exactly once after the skip and before the next turn begins.
    expected_phases_without_skip = ("prepare",)
    own = [
        boundary
        for boundary in observation.boundaries
        if boundary.player == player and boundary.turn == skipped_turn
    ]
    expected_own = (
        [
            TurnBoundary(PHASE_START_EVENT, player, skipped_turn, phase, None)
            for phase in expected_phases_without_skip
        ]
        + [
            TurnBoundary(PHASE_END_EVENT, player, skipped_turn, phase, None)
            for phase in expected_phases_without_skip
        ]
        + [TurnBoundary(TURN_END_EVENT, player, skipped_turn, skipped_phase, False)]
    )
    if own != expected_own:
        return {"TP4"}
    next_start = next(
        (
            index
            for index, boundary in enumerate(observation.boundaries)
            if boundary.timing == PHASE_START_EVENT and boundary.turn > skipped_turn
        ),
        None,
    )
    own_end = observation.boundaries.index(expected_own[-1])
    return set() if next_start is not None and own_end < next_start else {"TP4"}


class _SchedulePhaseSkip(TriggerSource):
    """Trusted test hook that schedules a real scheduler skip at phase start."""

    def __init__(self, player: PlayerId, phase: str, reason: str) -> None:
        self.player = player
        self.phase = phase
        self.reason = reason
        self.applied = False

    def collect(
        self, timing: str, event: GameEvent, state: GameState
    ) -> tuple[TriggerInvocation, ...]:
        del timing, state
        if self.applied or event.timing != PHASE_START_EVENT:
            return ()
        if event.payload.get("player") != int(self.player):
            return ()

        async def schedule(
            runtime: GameRuntime,
            event: GameEvent,
            player: PlayerId,
            instance: int | None,
        ) -> None:
            del event, player, instance
            self.applied = True
            runtime.scheduler.schedule_turn_phase_skip(self.player, self.phase, self.reason)

        return (
            TriggerInvocation(
                skill=SkillId("test.s0-turn-phase-evidence/schedule-skip"),
                player=self.player,
                instance=None,
                order=(0, 0, 0),
                handler=schedule,
                declaration_id="test.s0-turn-phase-evidence/schedule-skip",
            ),
        )


def _prepare_trigger(owner: BoundPlayer, event: Any) -> bool:
    payload = getattr(event, "payload", {})
    return bool(
        isinstance(payload, dict)
        and payload.get("player") == int(owner.id)
        and payload.get("phase") == "prepare"
    )


class EarlyDeparture(General):
    id = "test.s0-turn-phase-evidence.early-departure"
    name = "early-departure"
    faction = "test"
    max_health = 4

    depart = Skill("early departure", id=EARLY_DEPARTURE)

    @depart.trigger(PHASE_START.where(_prepare_trigger))
    async def depart_now(self: BoundPlayer, _event: Any) -> None:
        await self.commit_skill()
        await self.damage(self, 4)
        await self.record_use(
            summary="outer trigger resumed after nonterminal self-death",
            details={"alive_after_damage": bool(self.alive)},
        )


class TurnEndObserver(General):
    id = "test.s0-turn-phase-evidence.turn-end-observer"
    name = "turn-end-observer"
    faction = "test"
    max_health = 4

    observe = Skill("observe turn end", id=TURN_END_OBSERVER)

    @observe.trigger(TURN_END)
    async def observe_turn_end(self: BoundPlayer, event: Any) -> None:
        await self.commit_skill()
        await self.record_use(
            summary="turn-end observer ran",
            details={
                "turn": event.payload.get("turn"),
                "player": event.payload.get("player"),
                "ended_early": event.payload.get("ended_early"),
            },
        )


def _book(*generals: type[General]) -> RuleBook:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-turn-phase-evidence",
            version="1",
            generals=generals,
        ),
        digest="e" * 64,
    )
    return RuleBook(registry.resolve())


def test_living_turn_matches_independent_six_phase_and_turn_end_order() -> None:
    runtime, _rules, recorder, _ids = _runtime({}, seats=(1, 2))
    state = runtime.state
    runtime.scheduler = TurnScheduler(
        TURN_PHASES,
        (P1, P2),
        lambda player: state.players[player].alive,
    )

    result = drive(runtime, run_game(runtime, max_phases=len(TURN_PHASES)))

    assert result.stop_reason == "max_phases"
    assert (result.phases_played, result.turns_started) == (len(TURN_PHASES), 1)
    observation = TurnBoundaryObservation(
        boundaries=_boundaries(recorder),
        observer_turns=(),
        outer_completed_before_turn_end=True,
    )
    assert (
        _living_turn_violations(
            observation,
            player=int(P1),
            turn=1,
            phases=TURN_PHASES,
        )
        == set()
    )
    assert len(state.hand(P1)) == 2
    assert state.invariant_violations() == []

    # Counterfactual observations rejected by the same independent oracle.
    correct = observation.boundaries
    assert _living_turn_violations(
        replace(observation, boundaries=correct[:-1]),
        player=int(P1),
        turn=1,
        phases=TURN_PHASES,
    )
    duplicated = (*correct, TurnBoundary(TURN_END_EVENT, int(P1), 1, "end", False))
    assert _living_turn_violations(
        replace(observation, boundaries=duplicated),
        player=int(P1),
        turn=1,
        phases=TURN_PHASES,
    )
    swapped = list(correct)
    swapped[0], swapped[1] = swapped[1], swapped[0]
    assert _living_turn_violations(
        replace(observation, boundaries=tuple(swapped)),
        player=int(P1),
        turn=1,
        phases=TURN_PHASES,
    )
    early_flag = (*correct[:-1], replace(correct[-1], ended_early=True))
    assert _living_turn_violations(
        replace(observation, boundaries=early_flag),
        player=int(P1),
        turn=1,
        phases=TURN_PHASES,
    )


def test_skipped_final_phase_still_closes_its_turn_once_without_phase_boundaries() -> None:
    runtime, _rules, recorder, _ids = _runtime({}, seats=(1, 2))
    state = runtime.state
    phases = ("prepare", "end")
    runtime.scheduler = TurnScheduler(
        phases,
        (P1, P2),
        lambda player: state.players[player].alive,
    )
    skip_hook = _SchedulePhaseSkip(P1, "end", "evidence scheduled skip")
    runtime.triggers = skip_hook

    result = drive(runtime, run_game(runtime, max_phases=3))

    assert skip_hook.applied
    assert result.stop_reason == "max_phases"
    assert (result.phases_played, result.turns_started) == (3, 2)
    observation = TurnBoundaryObservation(
        boundaries=_boundaries(recorder),
        observer_turns=(),
        outer_completed_before_turn_end=True,
    )
    assert _skipped_turn_violations(observation, skipped_phase="end") == set()
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    skipped = [event for event in events if event.timing == PHASE_SKIPPED_EVENT]
    assert len(skipped) == 1
    assert (skipped[0].actor, skipped[0].payload["phase"], skipped[0].payload["turn"]) == (
        P1,
        "end",
        1,
    )
    assert skipped[0].seq < next(
        event.seq for event in events if event.timing == TURN_END_EVENT and event.actor == P1
    )
    assert not [
        event
        for event in events
        if event.actor == P1
        and event.payload.get("phase") == "end"
        and event.timing in {PHASE_START_EVENT, PHASE_END_EVENT}
    ]

    correct = observation.boundaries
    without_turn_end = tuple(
        boundary
        for boundary in correct
        if not (boundary.timing == TURN_END_EVENT and boundary.player == int(P1))
    )
    assert _skipped_turn_violations(
        replace(observation, boundaries=without_turn_end),
        skipped_phase="end",
    )
    departed_phase_resumed = (
        *without_turn_end[:2],
        TurnBoundary(PHASE_START_EVENT, int(P1), 1, "end", None),
        *without_turn_end[2:],
    )
    assert _skipped_turn_violations(
        replace(observation, boundaries=departed_phase_resumed),
        skipped_phase="end",
    )
    first_turn_end = next(
        index
        for index, boundary in enumerate(correct)
        if boundary.timing == TURN_END_EVENT and boundary.player == int(P1)
    )
    duplicated_first_turn_end = (
        *correct[: first_turn_end + 1],
        correct[first_turn_end],
        *correct[first_turn_end + 1 :],
    )
    assert _skipped_turn_violations(
        replace(observation, boundaries=duplicated_first_turn_end),
        skipped_phase="end",
    )


def test_departed_current_player_closes_turn_after_current_event_before_next_turn() -> None:
    runtime, _rules, recorder, _ids = _identity_runtime(
        {},
        policies={P1: ScriptedPolicy(lambda _o, _r, c: pick(c.options[0].handle))},
    )
    state = runtime.state
    runtime.triggers = _book(EarlyDeparture, TurnEndObserver)
    runtime.grant_skill(P4, EARLY_DEPARTURE)
    runtime.grant_skill(P1, TURN_END_OBSERVER)
    runtime.scheduler = TurnScheduler(
        ("prepare", "judge", "draw", "play", "discard", "end"),
        (P4, P5, P6, P7, P8, P1, P2, P3),
        lambda player: state.players[player].alive,
    )

    result = drive(runtime, run_game(runtime, max_phases=2))

    assert result.stop_reason == "max_phases"
    assert (result.phases_played, result.turns_started) == (2, 2)
    assert not state.players[P4].alive and state.players[P5].alive
    assert state.current_player == P5 and state.current_phase == "prepare"
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    turn_end_events = [event for event in events if event.timing == TURN_END_EVENT]
    assert len(turn_end_events) == 1
    turn_end = turn_end_events[0]
    assert (turn_end.actor, turn_end.payload["turn"], turn_end.payload["ended_early"]) == (
        P4,
        1,
        True,
    )
    outer_use = next(
        event
        for event in events
        if event.timing == "skill_used" and event.source_skill == EARLY_DEPARTURE
    )
    assert outer_use.seq < turn_end.seq
    observer_opportunities = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord)
        and record.skill == TURN_END_OBSERVER
        and record.status == "opportunity"
    ]
    assert len(observer_opportunities) == 1
    observer_use = next(
        event
        for event in events
        if event.timing == "skill_used" and event.source_skill == TURN_END_OBSERVER
    )
    assert observer_use.parent == turn_end.id
    next_turn_start = next(
        event
        for event in events
        if event.timing == PHASE_START_EVENT
        and event.actor == P5
        and event.payload.get("phase") == "prepare"
    )
    assert turn_end.seq < observer_use.seq < next_turn_start.seq
    assert observer_use.payload["turn"] == 1
    assert observer_use.payload["ended_early"] is True
    public_p1 = build_production_observation(runtime, P1)
    public_p5 = build_production_observation(runtime, P5)
    assert public_p1.public_events == public_p5.public_events
    public_turn_ends = [event for event in public_p1.public_events if event.kind == TURN_END_EVENT]
    assert len(public_turn_ends) == 1
    assert public_turn_ends[0].actor == P4 and public_turn_ends[0].targets == (P4,)
    assert state.invariant_violations() == []

    observation = TurnBoundaryObservation(
        boundaries=_boundaries(recorder),
        observer_turns=(1,),
        outer_completed_before_turn_end=outer_use.seq < turn_end.seq,
    )
    assert (
        _early_departure_violations(
            observation,
            departed=int(P4),
            next_player=int(P5),
        )
        == set()
    )

    # A missing/duplicated end, resuming the departed character, loading the
    # next turn too early, skipping living turn-end listeners, or cutting off
    # the currently running outer event must all fail the same oracle.
    assert _early_departure_violations(
        replace(observation, observer_turns=()),
        departed=int(P4),
        next_player=int(P5),
    )
    assert _early_departure_violations(
        replace(observation, outer_completed_before_turn_end=False),
        departed=int(P4),
        next_player=int(P5),
    )
    correct = observation.boundaries
    end_index = next(i for i, item in enumerate(correct) if item.timing == TURN_END_EVENT)
    assert _early_departure_violations(
        replace(observation, boundaries=correct[:end_index] + correct[end_index + 1 :]),
        departed=int(P4),
        next_player=int(P5),
    )
    next_index = next(
        i
        for i, item in enumerate(correct)
        if item.timing == PHASE_START_EVENT and item.player == int(P5)
    )
    reordered = list(correct)
    reordered[end_index], reordered[next_index] = reordered[next_index], reordered[end_index]
    assert _early_departure_violations(
        replace(observation, boundaries=tuple(reordered)),
        departed=int(P4),
        next_player=int(P5),
    )
    resumed_departed = (
        *correct[: end_index + 1],
        TurnBoundary(PHASE_START_EVENT, int(P4), 1, "judge", None),
        *correct[end_index + 1 :],
    )
    assert _early_departure_violations(
        replace(observation, boundaries=resumed_departed),
        departed=int(P4),
        next_player=int(P5),
    )


def _accept_and_choose_first(
    _observation: Observation,
    _request: DecisionRequest,
    choice: ChoiceView,
) -> Selection:
    if choice.kind == "options":
        return pick(choice.options[0].handle)
    if choice.kind == "subset":
        return Selection("list", items=(pick(choice.options[0].handle),))
    if choice.kind == "optional":
        child = choice.children[0]
        return Selection(
            "some",
            items=(Selection("list", items=(pick(child.options[0].handle),)),),
        )
    raise AssertionError(f"unexpected choice kind {choice.kind}")


def test_guo_jia_yi_ji_observes_a_departed_current_players_turn_end_once() -> None:
    registry = ContentRegistry()
    loader = ExtensionLoader(registry)
    loader.load_source(GUO_JIA_SOURCE)
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-turn-phase-evidence.guo-jia-support",
            version="1",
            generals=(EarlyDeparture,),
        ),
        digest="d" * 64,
    )
    runtime, _rules, recorder, _ids = _identity_runtime(
        {},
        policies={P1: ScriptedPolicy(_accept_and_choose_first)},
    )
    state = runtime.state
    runtime.triggers = RuleBook(registry.resolve())
    runtime.grant_skill(P4, EARLY_DEPARTURE)
    runtime.grant_skill(P1, YI_JI)
    runtime.grant_skill(P2, SHENG_LUN)
    runtime.scheduler = TurnScheduler(
        TURN_PHASES,
        (P4, P5, P6, P7, P8, P1, P2, P3),
        lambda player: state.players[player].alive,
    )

    result = drive(runtime, run_game(runtime, max_phases=2))

    assert result.stop_reason == "max_phases"
    assert not state.players[P4].alive
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    assert len([event for event in events if event.timing == TURN_END_EVENT]) == 1
    yi_ji_stages = [
        record.status
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == YI_JI
    ]
    assert yi_ji_stages == ["opportunity", "started", "committed", "completed"]
    turns = runtime.scheduler.turns_started
    assert [player for _turn, player, _round, _extra in turns] == [P4, P2]
    assert turns[-1][3] is True
    assert state.current_player == P2 and state.current_phase == "prepare"


def test_turn_phase_evidence_scheduler_helpers_validate_inputs() -> None:
    scheduler = TurnScheduler(("prepare",), (P1,), lambda _player: True)
    for invalid in (0, -1, True, "1"):
        try:
            scheduler.has_pending_phase_for_turn(cast(Any, invalid))
        except ValueError:
            continue
        raise AssertionError(f"invalid turn id {invalid!r} must be rejected")


def test_turn_phase_evidence_is_linked_and_formal_admission_stays_blocked() -> None:
    data = json.loads(REVIEW_MAP.read_text(encoding="utf-8"))
    review = next(item for item in data["reviews"] if item["id"] == "review.turn-phases")
    assert review["obligation"] == "timing:turn-phases"
    assert review["status"] == "pass_narrow"
    assert review["source_locator"].startswith(f"{data['baseline']} sn=115")
    assert {item["id"] for item in review["independent_expectations"]} == {
        "TP1",
        "TP2",
        "TP3",
        "TP4",
    }
    assert {item["id"] for item in review["counterfactual_mutations"]} == {
        "TPM1",
        "TPM2",
        "TPM3",
        "TPM4",
    }
    verification = review["evidence_verification"]
    assert verification["test_module"] == "tests/test_s0_turn_phase_evidence.py"
    assert verification["admission"]["status"] == "blocked"
    assert verification["admission"]["formal_covered"] is False

    known_tests: set[str] = set()
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        known_tests.update(
            f"tests/{path.name}::{node.name}"
            for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
        )
    assert set(review["evidence_tests"]) <= known_tests
    for spec in review["implementation"]:
        module_name, attribute = spec.split(":", 1)
        target: Any = importlib.import_module(module_name)
        for part in attribute.split("."):
            assert hasattr(target, part), spec
            target = getattr(target, part)

    catalog = load_candidate_catalog(S0 / "manifest")
    ledger = load_ledger(S0 / "coverage.candidate.json")
    report = evaluate_admission(catalog, ledger)
    assert catalog.status == "candidate-not-locked"
    assert report.status == "blocked"
    assert (report.required, report.covered) == (130, 0)
    assert {"RULESET_NOT_FROZEN", "MISSING_COVERAGE"} <= {issue.code for issue in report.issues}
