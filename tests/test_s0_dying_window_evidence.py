"""Independent conformance evidence for production dying rescue windows."""

from __future__ import annotations

import ast
import importlib
import json
from collections import deque
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from sgs.contracts.action import CommitCardActionView
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.experiment import evaluate_admission, load_candidate_catalog, load_ledger
from sgs.rules.standard_military.basic import PEACH, WINE
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import (
    P1,
    P2,
    P3,
    P4,
)
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime

ROOT = Path(__file__).resolve().parents[1]
S0 = ROOT / "rulesets" / "standard-military" / "s0"
MAP_PATH = S0 / "review-map.candidate.json"
DYING_RESCUE = "standard_military.basic/dying_rescue"


def _dying_decisions(recorder: MemoryRecorder) -> list[DecisionRecord]:
    return [
        record
        for record in recorder.records
        if isinstance(record, DecisionRecord) and record.context == DYING_RESCUE
    ]


def _option_names(view: ChoiceView) -> tuple[str, ...]:
    assert view.kind == "optional" and len(view.children) == 1
    inner = view.children[0]
    assert inner.kind == "options" and inner.options
    names: list[str] = []
    for option in inner.options:
        assert option.action is not None
        action = option.action.typed()
        assert isinstance(action, CommitCardActionView)
        names.append(action.name)
    return tuple(names)


def _selected_name(record: DecisionRecord) -> str:
    assert record.selected is not None and record.selected.kind == "some"
    assert len(record.selected.items) == 1
    handle = record.selected.items[0].handle
    assert handle is not None
    inner = record.view.children[0]
    for option in inner.options:
        if option.handle == handle:
            assert option.action is not None
            action = option.action.typed()
            assert isinstance(action, CommitCardActionView)
            return action.name
    raise AssertionError(f"selected handle {handle!r} is not in the offered response view")


@dataclass(frozen=True, slots=True)
class DyingWindowObservation:
    seat_order: tuple[PlayerId, ...]
    current_turn_player: PlayerId
    target: PlayerId
    entered_health: int
    decisions: tuple[tuple[PlayerId, bool], ...]
    accepted_rescuers: tuple[PlayerId, ...]
    health_after: int
    died: bool


def _segments(
    decisions: tuple[tuple[PlayerId, bool], ...],
) -> tuple[tuple[tuple[PlayerId, bool], ...], ...]:
    segments: list[tuple[tuple[PlayerId, bool], ...]] = []
    current: list[tuple[PlayerId, bool]] = []
    for decision in decisions:
        current.append(decision)
        if decision[1]:
            segments.append(tuple(current))
            current = []
    if current:
        segments.append(tuple(current))
    return tuple(segments)


def _dying_window_violations(observation: DyingWindowObservation) -> set[str]:
    """Check sn=118 N/O dying order and restart-without-wrap constraints."""

    violations: set[str] = set()
    if observation.current_turn_player not in observation.seat_order:
        return {"W1", "W2", "W3"}
    anchor_index = observation.seat_order.index(observation.current_turn_player)
    anchor_order = observation.seat_order[anchor_index:] + observation.seat_order[:anchor_index]
    positions = {player: index for index, player in enumerate(anchor_order)}
    accepted_players = tuple(player for player, accepted in observation.decisions if accepted)
    if accepted_players != observation.accepted_rescuers:
        violations.add("W1")
    segments = _segments(observation.decisions)
    if not segments:
        if observation.accepted_rescuers or not observation.died or observation.health_after > 0:
            violations.add("W1")
        return violations
    previous_rescuer: PlayerId | None = None
    lower_bound = 0
    for segment in segments:
        previous_position = lower_bound - 1
        for player, _accepted in segment:
            position = positions.get(player)
            if position is None:
                violations.add("W1")
                continue
            # First segment starts at the turn anchor; later segments start at
            # the previous rescuer and never wrap to earlier seats.
            if position < lower_bound or position <= previous_position:
                violations.add("W1")
            previous_position = position
        if segment[-1][1]:
            previous_rescuer = segment[-1][0]
            if previous_rescuer not in positions:
                violations.add("W2")
                break
            lower_bound = positions[previous_rescuer]
            if lower_bound < 0:
                violations.add("W2")
                break
    if observation.died:
        if observation.health_after != 0:
            violations.add("W3")
    else:
        if observation.health_after <= 0:
            violations.add("W3")
        # A rescued living target exits immediately; no trailing decline or
        # extra window may be requested after the successful rescue.
        if not observation.decisions[-1][1]:
            violations.add("W3")
    return violations


@dataclass(frozen=True, slots=True)
class RescueMaterialObservation:
    target: PlayerId
    target_offer_names: tuple[tuple[str, ...], ...]
    selected_names: tuple[str, ...]
    other_decision_count: int
    other_wine_retained: bool
    rescues: tuple[tuple[PlayerId, str], ...]
    recovered: tuple[int, ...]
    causal_complete: bool
    processing_empty: bool
    discard_names: tuple[str, ...]


def _rescue_material_violations(observation: RescueMaterialObservation) -> set[str]:
    """Check sn=121 Peach/Wine eligibility and rescue card lifecycle constraints."""

    violations: set[str] = set()
    allowed = frozenset({PEACH, WINE})
    if observation.other_decision_count != 0 or not observation.other_wine_retained:
        violations.add("M1")
    if any(not offers or not set(offers) <= allowed for offers in observation.target_offer_names):
        violations.add("M1")
    for rescuer, card_name in observation.rescues:
        if card_name not in allowed or (card_name == WINE and rescuer != observation.target):
            violations.add("M1")
    if len(observation.selected_names) != len(observation.rescues):
        violations.add("M2")
    for index, selected in enumerate(observation.selected_names):
        if index >= len(observation.target_offer_names):
            violations.add("M2")
            continue
        if selected not in observation.target_offer_names[index]:
            violations.add("M2")
    if len(observation.recovered) != len(observation.rescues) or any(
        amount != 1 for amount in observation.recovered
    ):
        violations.add("M2")
    expected_discard = tuple(card_name for _rescuer, card_name in observation.rescues)
    if (
        not observation.causal_complete
        or not observation.processing_empty
        or observation.discard_names != expected_discard
    ):
        violations.add("M3")
    return violations


def _observe_restarted_window() -> DyingWindowObservation:
    expected: deque[tuple[PlayerId, bool]] = deque(
        (
            (P1, False),
            (P2, False),
            (P3, True),
            (P4, True),
        )
    )

    def choose(
        observation: Observation,
        request: DecisionRequest,
        choice: ChoiceView,
    ) -> Selection:
        assert request.context.reason == DYING_RESCUE
        assert expected, "dying policy was asked more times than expected"
        player, accept = expected.popleft()
        assert observation.observer == player
        if accept:
            inner = choice.children[0]
            return Selection("some", items=(pick(inner.options[0].handle),))
        return Selection("none")

    policy = ScriptedPolicy(choose)
    runtime, rules, recorder, ids = _basic_runtime(
        {
            1: (PEACH, PEACH),
            2: (PEACH,),
            3: (PEACH,),
            4: (PEACH,),
        },
        seats=(1, 2, 3, 4),
        policies={player: policy for player in (P1, P2, P3, P4)},
    )
    state = runtime.state
    state.players[P2].health = -2
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.context.resolve_dying(P2, P1))

    assert expected == deque()
    assert [record.player for record in _dying_decisions(recorder)] == [P1, P2, P3, P4]
    assert state.hand(P1) == (ids[1][0], ids[1][1])
    assert state.invariant_violations() == []
    return DyingWindowObservation(
        seat_order=(P1, P2, P3, P4),
        current_turn_player=P1,
        target=P2,
        entered_health=-2,
        decisions=tuple(
            (record.player, record.selected is not None and record.selected.kind == "some")
            for record in _dying_decisions(recorder)
        ),
        accepted_rescuers=tuple(rescue.rescuer for rescue in outcome.rescues),
        health_after=outcome.health_after,
        died=outcome.died,
    )


def _observe_material_eligibility() -> RescueMaterialObservation:
    calls = 0

    def choose(
        observation: Observation,
        request: DecisionRequest,
        choice: ChoiceView,
    ) -> Selection:
        nonlocal calls
        assert request.context.reason == DYING_RESCUE
        assert observation.observer == P2
        calls += 1
        names = _option_names(choice)
        expected = {PEACH, WINE} if calls == 1 else {WINE}
        assert set(names) == expected
        inner = choice.children[0]
        target_name = PEACH if calls == 1 else WINE
        option = None
        for item in inner.options:
            assert item.action is not None
            action = item.action.typed()
            assert isinstance(action, CommitCardActionView)
            if action.name == target_name:
                option = item
                break
        assert option is not None
        return Selection("some", items=(pick(option.handle),))

    policy = ScriptedPolicy(choose)
    runtime, rules, recorder, ids = _basic_runtime(
        {1: (WINE,), 2: (PEACH, WINE)},
        seats=(1, 2),
        policies={P1: policy, P2: policy},
    )
    state = runtime.state
    other_wine = ids[1][0]
    state.players[P2].health = -1
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.context.resolve_dying(P2, P1))

    decisions = _dying_decisions(recorder)
    assert calls == 2 and len(decisions) == 2
    assert all(record.player == P2 for record in decisions)
    rescues = tuple((rescue.rescuer, state.cards[rescue.card].name) for rescue in outcome.rescues)
    causal_complete = all(
        rescue.use is not None
        and rescue.effect is not None
        and rescue.materials == (rescue.card,)
        and rescue.additional_materials == ()
        and rescue.use.user == rescue.rescuer
        and rescue.use.targets == (P2,)
        and rescue.effect.target == P2
        for rescue in outcome.rescues
    )
    processing = ZoneRef(ZoneKind.PROCESSING)
    discard = ZoneRef(ZoneKind.DISCARD)
    assert state.hand(P1) == (other_wine,)
    assert state.invariant_violations() == []
    return RescueMaterialObservation(
        target=P2,
        target_offer_names=tuple(_option_names(record.view) for record in decisions),
        selected_names=tuple(_selected_name(record) for record in decisions),
        other_decision_count=sum(1 for record in decisions if record.player == P1),
        other_wine_retained=state.hand(P1) == (other_wine,),
        rescues=rescues,
        recovered=tuple(rescue.recovery.recovered for rescue in outcome.rescues),
        causal_complete=causal_complete,
        processing_empty=(state.cards_in(processing) == ()),
        discard_names=tuple(state.cards[card].name for card in state.cards_in(discard)),
    )


def test_production_rescue_windows_restart_from_rescuer_without_wrapping() -> None:
    observation = _observe_restarted_window()

    assert observation.entered_health == -2
    assert observation.decisions == (
        (P1, False),
        (P2, False),
        (P3, True),
        (P4, True),
    )
    assert observation.accepted_rescuers == (P3, P4)
    assert observation.health_after == 0 and observation.died
    assert _dying_window_violations(observation) == set()


def test_production_rescue_peach_wine_eligibility_and_material_lifecycle() -> None:
    observation = _observe_material_eligibility()

    assert observation.target_offer_names == ((PEACH, WINE), (WINE,))
    assert observation.selected_names == (PEACH, WINE)
    assert observation.rescues == ((P2, PEACH), (P2, WINE))
    assert observation.recovered == (1, 1)
    assert observation.discard_names == (PEACH, WINE)
    assert _rescue_material_violations(observation) == set()


def test_counterfactual_dying_mutations_are_rejected_by_same_oracles() -> None:
    windows = DyingWindowObservation(
        seat_order=(P1, P2, P3, P4),
        current_turn_player=P1,
        target=P2,
        entered_health=-2,
        decisions=((P1, False), (P2, False), (P3, True), (P4, True)),
        accepted_rescuers=(P3, P4),
        health_after=0,
        died=True,
    )
    assert _dying_window_violations(windows) == set()
    assert "W1" in _dying_window_violations(
        replace(
            windows,
            decisions=((P1, False), (P2, False), (P3, True), (P1, False), (P4, True)),
        )
    )
    assert "W1" in _dying_window_violations(
        replace(
            windows,
            decisions=((P1, False), (P2, False), (P3, True), (P4, True), (P1, False)),
        )
    )
    assert "W1" in _dying_window_violations(
        replace(
            windows,
            decisions=((P1, False), (P1, False), (P2, False), (P3, True), (P4, True)),
        )
    )
    assert "W1" in _dying_window_violations(replace(windows, accepted_rescuers=(P3, P1)))

    rescued = replace(
        windows,
        decisions=((P2, True),),
        accepted_rescuers=(P2,),
        health_after=1,
        died=False,
    )
    assert _dying_window_violations(rescued) == set()
    assert "W3" in _dying_window_violations(replace(rescued, decisions=((P2, True), (P2, False))))
    assert "W3" in _dying_window_violations(replace(windows, health_after=-1))

    materials = RescueMaterialObservation(
        target=P2,
        target_offer_names=((PEACH, WINE), (WINE,)),
        selected_names=(PEACH, WINE),
        other_decision_count=0,
        other_wine_retained=True,
        rescues=((P2, PEACH), (P2, WINE)),
        recovered=(1, 1),
        causal_complete=True,
        processing_empty=True,
        discard_names=(PEACH, WINE),
    )
    assert _rescue_material_violations(materials) == set()
    assert "M1" in _rescue_material_violations(replace(materials, other_decision_count=1))
    assert "M1" in _rescue_material_violations(replace(materials, other_wine_retained=False))
    assert "M1" in _rescue_material_violations(replace(materials, rescues=((P1, WINE), (P2, WINE))))
    assert "M2" in _rescue_material_violations(replace(materials, selected_names=("杀", WINE)))
    assert "M2" in _rescue_material_violations(replace(materials, recovered=(0, 1)))
    assert "M3" in _rescue_material_violations(replace(materials, causal_complete=False))
    assert "M3" in _rescue_material_violations(replace(materials, processing_empty=False))
    assert "M3" in _rescue_material_violations(replace(materials, discard_names=(PEACH,)))


def _test_nodes() -> set[str]:
    nodes: set[str] = set()
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                nodes.add(f"tests/{path.name}::{node.name}")
    return nodes


def test_dying_window_evidence_is_linked_and_admission_stays_blocked() -> None:
    data = json.loads(MAP_PATH.read_text(encoding="utf-8"))
    review = next(item for item in data["reviews"] if item["id"] == "review.dying-window-evidence")
    assert review["obligation"] == "timing:dying-interruption"
    assert review["source_locator"].startswith(f"{data['baseline']} sn=118 N/O")
    verification = review["evidence_verification"]
    assert verification["test_module"] == "tests/test_s0_dying_window_evidence.py"
    assert {item["id"] for item in review["independent_expectations"]} == {
        "W1",
        "W2",
        "W3",
        "M1",
        "M2",
        "M3",
    }
    assert {item["id"] for item in review["counterfactual_mutations"]} == {
        "WM1",
        "WM2",
        "WM3",
        "MM1",
        "MM2",
        "MM3",
    }
    known_tests = _test_nodes()
    for node_id in review["evidence_tests"]:
        assert node_id in known_tests
    for spec in review["implementation"]:
        module_name, attribute = spec.split(":", 1)
        target: Any = importlib.import_module(module_name)
        for part in attribute.split("."):
            assert hasattr(target, part), spec
            target = getattr(target, part)

    catalog = load_candidate_catalog(S0 / "manifest")
    ledger = load_ledger(S0 / "coverage.candidate.json")
    report = evaluate_admission(catalog, ledger)
    assert ledger.entries == ()
    assert catalog.status == "candidate-not-locked"
    assert report.status == "blocked"
    assert (report.required, report.covered) == (130, 0)
    assert verification["admission"] == {
        "status": "blocked",
        "formal_covered": False,
        "reason": (
            "ruleset remains candidate-not-locked; candidate obligation evidence "
            "does not change the 130-required/0-covered admission report"
        ),
    }
