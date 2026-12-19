"""Independent conformance evidence for the draw-pile refill obligation."""

from __future__ import annotations

import ast
import copy
import importlib
import json
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.trace import EventRecord
from sgs.engine.randomness import SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import Card, ZoneKind, ZoneRef
from sgs.experiment import evaluate_admission, load_candidate_catalog, load_ledger
from sgs.rules.domain import RuleContext
from sgs.rules.domain.deck import draw_with_recycle
from sgs.rules.outcome import GameDraw
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import build_runtime, drive

ROOT = Path(__file__).resolve().parents[1]
S0 = ROOT / "rulesets" / "standard-military" / "s0"
MAP_PATH = S0 / "review-map.candidate.json"
P1, P2 = PlayerId(1), PlayerId(2)
DECK = ZoneRef(ZoneKind.DECK)
DISCARD = ZoneRef(ZoneKind.DISCARD)


def _cards(count: int) -> tuple[Card, ...]:
    return tuple(
        Card(CardId(index), "杀", "spade", (index % 13) + 1) for index in range(1, count + 1)
    )


class _RecordingChance:
    def __init__(self, seed: int) -> None:
        self._inner = SeededChanceOracle(seed)
        self.calls: list[tuple[str, int, int, str, int]] = []

    def answer(self, stream: str, lower: int, upper: int, purpose: str) -> int:
        value = self._inner.answer(stream, lower, upper, purpose)
        self.calls.append((stream, lower, upper, purpose, value))
        return value


@dataclass(frozen=True)
class RefillObservation:
    deck_before: tuple[int, ...]
    discard_before: tuple[int, ...]
    hand_before: tuple[int, ...]
    requested: int
    drawn: tuple[int, ...]
    deck_after: tuple[int, ...]
    discard_after: tuple[int, ...]
    hand_after: tuple[int, ...]
    shuffle_streams: tuple[str, ...]


def _partition_runtime(
    deck: tuple[int, ...], discard: tuple[int, ...], *, seed: int = 53
) -> tuple[GameRuntime, RuleContext, MemoryRecorder, _RecordingChance]:
    used = {1, *deck, *discard}
    total = max(used) + 1
    runtime, _rules, recorder = build_runtime(cards=_cards(total), hands={1: (1,)}, seed=seed)
    state = runtime.state
    state.move_cards(state.cards_in(DECK), ZoneRef(ZoneKind.HAND, P2))
    state.move_cards(tuple(CardId(card) for card in deck), DECK, placement="append")
    state.move_cards(tuple(CardId(card) for card in discard), DISCARD, placement="append")
    chance = _RecordingChance(seed)
    runtime._chance_oracle = chance
    return runtime, RuleContext.wrap(runtime), recorder, chance


def _observe(
    runtime: GameRuntime,
    context: RuleContext,
    requested: int,
    chance: _RecordingChance,
) -> RefillObservation:
    state = runtime.state
    deck_before = tuple(int(card) for card in state.cards_in(DECK))
    discard_before = tuple(int(card) for card in state.cards_in(DISCARD))
    hand_before = tuple(int(card) for card in state.hand(P1))
    chance.calls.clear()
    drawn = drive(
        runtime,
        draw_with_recycle(context, P1, requested, reason="s0-evidence/draw-refill"),
    )
    return RefillObservation(
        deck_before=deck_before,
        discard_before=discard_before,
        hand_before=hand_before,
        requested=requested,
        drawn=tuple(int(card) for card in drawn),
        deck_after=tuple(int(card) for card in state.cards_in(DECK)),
        discard_after=tuple(int(card) for card in state.cards_in(DISCARD)),
        hand_after=tuple(int(card) for card in state.hand(P1)),
        shuffle_streams=tuple(call[0] for call in chance.calls),
    )


def _violations(observation: RefillObservation) -> set[str]:
    """Check the source constraints without calling the production refill helper."""

    violations: set[str] = set()
    before_supply = Counter(observation.deck_before + observation.discard_before)
    after_supply = Counter(observation.drawn + observation.deck_after + observation.discard_after)
    if (
        len(observation.drawn) != observation.requested
        or before_supply != after_supply
        or observation.hand_after != observation.hand_before + observation.drawn
    ):
        violations.add("E4")

    deck_count = len(observation.deck_before)
    if deck_count >= observation.requested:
        if (
            observation.drawn != observation.deck_before[: observation.requested]
            or observation.deck_after != observation.deck_before[observation.requested :]
            or observation.discard_after != observation.discard_before
            or observation.shuffle_streams
        ):
            violations.add("E4")
        return violations

    label = "E1" if deck_count else "E2"
    if any(stream != "shuffle:discard" for stream in observation.shuffle_streams):
        violations.add(label)
    if deck_count and observation.drawn[:deck_count] != observation.deck_before:
        violations.add("E1")
    if observation.discard_after:
        violations.add(label)
    randomized_draw = observation.drawn[deck_count:]
    if Counter(randomized_draw + observation.deck_after) != Counter(observation.discard_before):
        violations.add(label)
    if len(observation.discard_before) > 1 and "shuffle:discard" not in observation.shuffle_streams:
        violations.add(label)
    return violations


def test_draw_refill_production_matches_independent_constraints() -> None:
    runtime, context, _recorder, chance = _partition_runtime((2, 3), (4, 5, 6, 7))
    short = _observe(runtime, context, 4, chance)
    assert _violations(short) == set()
    assert short.drawn[:2] == (2, 3)
    assert short.discard_after == ()

    runtime_empty, context_empty, _recorder, chance_empty = _partition_runtime(
        (), (2, 3, 4, 5, 6), seed=59
    )
    first = _observe(runtime_empty, context_empty, 3, chance_empty)
    assert _violations(first) == set()
    assert first.discard_after == ()

    runtime_replay, context_replay, _recorder, chance_replay = _partition_runtime(
        (), (2, 3, 4, 5, 6), seed=59
    )
    second = _observe(runtime_replay, context_replay, 3, chance_replay)
    assert second == first


@dataclass(frozen=True)
class ShortageObservation:
    before_state: dict[str, Any]
    after_state: dict[str, Any]
    added_records: tuple[Any, ...]
    shuffle_calls: tuple[str, ...]
    requested: int
    available: int
    purpose: str
    terminal: Any


def _shortage_violations(observation: ShortageObservation) -> set[str]:
    violations: set[str] = set()
    if observation.before_state != observation.after_state or observation.shuffle_calls:
        violations.add("E3")
    if observation.terminal != GameDraw(
        reason="draw_piles_insufficient",
        requested_cards=observation.requested,
        available_cards=observation.available,
        purpose=observation.purpose,
    ):
        violations.add("E3")
    added = observation.added_records
    if (
        len(added) != 1
        or not isinstance(added[0], EventRecord)
        or added[0].timing != "game.draw"
        or added[0].status != "completed"
        or added[0].payload
        != {
            "reason": "draw_piles_insufficient",
            "requested_cards": observation.requested,
            "available_cards": observation.available,
            "purpose": observation.purpose,
        }
    ):
        violations.add("E3")
    return violations


def test_shortage_ends_game_in_draw_and_counterfactual_partial_move_is_rejected() -> None:
    runtime, context, recorder, chance = _partition_runtime((2,), (3, 4))
    state = runtime.state
    before_state = state.snapshot()
    before_records = len(recorder.records)
    outcome = drive(runtime, draw_with_recycle(context, P1, 4, reason="s0-evidence/shortage"))
    observation = ShortageObservation(
        before_state=before_state,
        after_state=state.snapshot(),
        added_records=tuple(recorder.records[before_records:]),
        shuffle_calls=tuple(call[0] for call in chance.calls),
        requested=4,
        available=len(state.cards_in(DECK)) + len(state.cards_in(DISCARD)),
        purpose="s0-evidence/shortage",
        terminal=runtime.terminal,
    )
    assert observation.terminal == outcome
    assert _shortage_violations(observation) == set()

    mutated_state = copy.deepcopy(before_state)
    mutated_state["zones"]["deck:"] = mutated_state["zones"]["deck:"][1:]
    mutated = replace(observation, before_state=mutated_state)
    assert "E3" in _shortage_violations(mutated)
    missing_event = replace(observation, added_records=())
    assert "E3" in _shortage_violations(missing_event)
    wrong_winner = replace(observation, terminal={"side": "test", "winners": []})
    assert "E3" in _shortage_violations(wrong_winner)


def test_counterfactual_refill_mutations_are_rejected_by_the_same_oracle() -> None:
    correct = RefillObservation(
        deck_before=(2, 3),
        discard_before=(4, 5, 6, 7),
        hand_before=(1,),
        requested=4,
        drawn=(2, 3, 6, 4),
        deck_after=(7, 5),
        discard_after=(),
        hand_after=(1, 2, 3, 6, 4),
        shuffle_streams=("shuffle:discard",),
    )
    assert _violations(correct) == set()

    shuffle_combined = RefillObservation(
        deck_before=(2, 3),
        discard_before=(4, 5, 6, 7),
        hand_before=(1,),
        requested=4,
        drawn=(7, 6, 5, 4),
        deck_after=(3, 2),
        discard_after=(),
        hand_after=(1, 7, 6, 5, 4),
        shuffle_streams=("shuffle:combined",),
    )
    assert "E1" in _violations(shuffle_combined)

    no_recycle = RefillObservation(
        deck_before=(),
        discard_before=(4, 5, 6, 7),
        hand_before=(1,),
        requested=3,
        drawn=(),
        deck_after=(),
        discard_after=(4, 5, 6, 7),
        hand_after=(1,),
        shuffle_streams=(),
    )
    assert {"E2", "E4"} <= _violations(no_recycle)


def _test_nodes() -> set[str]:
    nodes: set[str] = set()
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                nodes.add(f"tests/{path.name}::{node.name}")
    return nodes


def test_candidate_evidence_is_linked_to_source_tests_and_blocked_gate() -> None:
    data = json.loads(MAP_PATH.read_text(encoding="utf-8"))
    review = next(item for item in data["reviews"] if item["id"] == "review.draw-refill")
    verification = review["evidence_verification"]
    assert review["obligation"] == "timing:draw-and-deck-recycle"
    assert review["source_locator"].startswith(f"{data['baseline']} sn=112 專題二")
    assert verification["test_module"] == "tests/test_s0_draw_refill_evidence.py"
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
    assert {issue.code for issue in report.issues} >= {"RULESET_NOT_FROZEN", "MISSING_COVERAGE"}
    assert verification["admission"] == {
        "status": "blocked",
        "formal_covered": False,
        "reason": (
            "ruleset remains candidate-not-locked; candidate obligation evidence does not "
            "change the 130-required/0-covered admission report"
        ),
    }
