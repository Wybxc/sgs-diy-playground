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

import pytest

from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.trace import EventRecord
from sgs.engine.randomness import SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import Card, SkillGrant, ZoneKind, ZoneRef
from sgs.experiment import evaluate_admission, load_candidate_catalog, load_ledger
from sgs.rules.domain import RuleContext, RuleViolation
from sgs.rules.domain.deck import draw_with_recycle
from sgs.rules.outcome import GameDraw
from sgs.rules.sdk import (
    ContentRegistry,
    ExtensionPackage,
    General,
    ModifierOp,
    ModifierSpec,
    RuleBook,
    Skill,
)
from sgs.rules.standard_military.phases import DRAW_PHASE, DrawPhaseOutcome, TurnPhaseRules
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import build_runtime, drive
from tests.test_standard_military_basic_rules import _runtime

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


def test_repeated_refills_have_no_hidden_cap_and_zero_request_does_not_refill() -> None:
    runtime, context, _recorder, chance = _partition_runtime((), (2, 3), seed=67)
    state = runtime.state
    first = _observe(runtime, context, 2, chance)
    assert _violations(first) == set()
    assert len(first.shuffle_streams) == 1
    state.move_cards(tuple(CardId(card) for card in first.drawn), DISCARD, placement="append")

    second = _observe(runtime, context, 2, chance)
    assert _violations(second) == set()
    assert len(second.shuffle_streams) == 1
    assert set(second.drawn) == {2, 3}
    assert state.cards_in(DECK) == () and state.cards_in(DISCARD) == ()

    zero_runtime, zero_context, _zero_recorder, zero_chance = _partition_runtime(
        (), (2, 3), seed=71
    )
    zero_state = zero_runtime.state
    zero_before = zero_state.snapshot()
    assert (
        drive(
            zero_runtime,
            draw_with_recycle(zero_context, P1, 0, reason="s0-evidence/zero"),
        )
        == ()
    )
    assert zero_state.snapshot() == zero_before
    assert zero_chance.calls == []
    assert zero_state.cards_in(DISCARD) == (CardId(2), CardId(3))


def test_production_draw_phase_uses_shared_refill_when_deck_is_empty() -> None:
    runtime, _basic, _recorder, _ids = _runtime({}, seats=(1, 2))
    state = runtime.state
    state.move_cards(tuple(state.cards_in(DECK)), DISCARD, placement="append")
    chance = _RecordingChance(73)
    runtime._chance_oracle = chance
    rules = TurnPhaseRules(runtime)
    runtime.set_phase_context(1, P1, DRAW_PHASE)
    before_deck = state.cards_in(DECK)
    before_discard = state.cards_in(DISCARD)

    outcome = drive(runtime, rules.resolve_draw_phase(P1))

    assert outcome == DrawPhaseOutcome(P1, 2, outcome.drawn)
    assert len(outcome.drawn) == 2
    assert set(outcome.drawn) <= set(before_discard)
    assert state.hand(P1) == outcome.drawn
    assert state.cards_in(DISCARD) == ()
    assert set(state.cards_in(DECK)) == set(before_discard) - set(outcome.drawn)
    assert len(chance.calls) == len(before_discard) - 1
    assert {call[0] for call in chance.calls} == {"shuffle:discard"}
    assert before_deck == ()
    assert len(state.cards) == 161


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


_BASE_DRAW_COUNT = 2
_ADD_ONE = SkillId("test.s0-draw-count.add-one")
_ADD_TWO = SkillId("test.s0-draw-count.add-two")
_SUBTRACT_FIVE = SkillId("test.s0-draw-count.subtract-five")
_SET_ZERO = SkillId("test.s0-draw-count.set-zero")
_SET_ONE = SkillId("test.s0-draw-count.set-one")
_PROHIBIT = SkillId("test.s0-draw-count.prohibit")


class _AddOne(General):
    id = "test.s0-draw-count.add-one"
    name = "draw-add-one"
    faction = "test"
    max_health = 4

    add_one = Skill("摸牌加一", id=_ADD_ONE)

    @add_one.modifier()
    def draw_modifier() -> ModifierSpec:
        return ModifierSpec("draw_count", 0, 0, ModifierOp.ADD, 1, "test draw +1")


class _AddTwo(General):
    id = "test.s0-draw-count.add-two"
    name = "draw-add-two"
    faction = "test"
    max_health = 4

    add_two = Skill("摸牌加二", id=_ADD_TWO)

    @add_two.modifier()
    def draw_modifier() -> ModifierSpec:
        return ModifierSpec("draw_count", 50, 50, ModifierOp.ADD, 2, "test draw +2")


class _SubtractFive(General):
    id = "test.s0-draw-count.subtract-five"
    name = "draw-subtract-five"
    faction = "test"
    max_health = 4

    subtract_five = Skill("摸牌减五", id=_SUBTRACT_FIVE)

    @subtract_five.modifier()
    def draw_modifier() -> ModifierSpec:
        return ModifierSpec("draw_count", 0, 0, ModifierOp.ADD, -5, "test draw -5")


class _SetZero(General):
    id = "test.s0-draw-count.set-zero"
    name = "draw-set-zero"
    faction = "test"
    max_health = 4

    set_zero = Skill("额定摸牌数为零", id=_SET_ZERO)

    @set_zero.modifier()
    def draw_modifier() -> ModifierSpec:
        return ModifierSpec("draw_count", 0, 0, ModifierOp.SET, 0, "test draw set zero")


class _SetOne(General):
    id = "test.s0-draw-count.set-one"
    name = "draw-set-one"
    faction = "test"
    max_health = 4

    set_one = Skill("非法改为非零", id=_SET_ONE)

    @set_one.modifier()
    def draw_modifier() -> ModifierSpec:
        return ModifierSpec("draw_count", 0, 0, ModifierOp.SET, 1, "test draw set one")


class _ProhibitDrawCount(General):
    id = "test.s0-draw-count.prohibit"
    name = "draw-prohibit"
    faction = "test"
    max_health = 4

    prohibit = Skill("禁止摸牌", id=_PROHIBIT)

    @prohibit.modifier()
    def draw_modifier() -> ModifierSpec:
        return ModifierSpec("draw_count", 0, 0, ModifierOp.PROHIBIT, 0, "test draw deny")


def _draw_modifier_book() -> RuleBook:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-draw-count",
            version="1",
            generals=(
                _AddOne,
                _AddTwo,
                _SubtractFive,
                _SetZero,
                _SetOne,
                _ProhibitDrawCount,
            ),
        ),
        digest="b" * 64,
    )
    return RuleBook(registry.resolve())


def _source_draw_count(
    deltas: tuple[int, ...],
    *,
    set_zero: bool = False,
    prohibited: bool = False,
) -> int:
    """Distilled sn=110 rated-draw formula without calling production helpers."""

    if prohibited or set_zero:
        return 0
    return max(_BASE_DRAW_COUNT + sum(deltas), 0)


@dataclass(frozen=True, slots=True)
class DrawCountObservation:
    deltas: tuple[int, ...]
    set_zero: bool
    prohibited: bool
    actual: int


def _draw_count_violations(observation: DrawCountObservation) -> set[str]:
    expected = _source_draw_count(
        observation.deltas,
        set_zero=observation.set_zero,
        prohibited=observation.prohibited,
    )
    return set() if observation.actual == expected else {"DC1"}


def test_rated_draw_count_obeys_confirmed_source_set_zero_and_additive_floor() -> None:
    book = _draw_modifier_book()
    cases = [
        ((), 2),
        ((_ADD_ONE,), 3),
        ((_ADD_ONE, _ADD_ONE, _SUBTRACT_FIVE), 0),
        ((_ADD_ONE, _SUBTRACT_FIVE, _ADD_TWO), 0),
        ((_SET_ZERO, _ADD_TWO), 0),
        ((_ADD_TWO, _SET_ZERO), 0),
        ((_PROHIBIT, _ADD_TWO), 0),
    ]
    for granted, expected in cases:
        runtime, _basic, recorder, _ids = _runtime({}, seats=(1, 2), triggers=book)
        state = runtime.state
        state.players[P1].skills.extend(
            SkillGrant(instance, skill_id) for instance, skill_id in enumerate(granted, start=1)
        )
        rules = TurnPhaseRules(runtime)
        before_state = state.snapshot()
        before_records = len(recorder.records)

        actual = rules.context.queries.draw_count(P1)

        assert actual == expected
        assert state.snapshot() == before_state
        assert len(recorder.records) == before_records
        observation = DrawCountObservation(
            deltas=tuple(
                {_ADD_ONE: 1, _ADD_TWO: 2, _SUBTRACT_FIVE: -5}.get(skill_id, 0)
                for skill_id in granted
            ),
            set_zero=_SET_ZERO in granted,
            prohibited=_PROHIBIT in granted,
            actual=actual,
        )
        assert _draw_count_violations(observation) == set()
        assert state.invariant_violations() == []


def test_production_draw_phase_uses_rated_formula_and_rejects_nonzero_set() -> None:
    book = _draw_modifier_book()

    runtime, _basic, _recorder, _ids = _runtime({}, seats=(1, 2), triggers=book)
    runtime.state.players[P1].skills.extend((SkillGrant(1, _ADD_ONE), SkillGrant(2, _ADD_ONE)))
    draw_rules = TurnPhaseRules(runtime)
    runtime.set_phase_context(1, P1, DRAW_PHASE)
    boosted = drive(runtime, draw_rules.resolve_draw_phase(P1))
    assert boosted == DrawPhaseOutcome(P1, 4, boosted.drawn)
    assert len(boosted.drawn) == 4
    assert runtime.state.hand(P1) == boosted.drawn

    zero_runtime, _basic, _zero_recorder, _ids = _runtime({}, seats=(1, 2), triggers=book)
    zero_runtime.state.players[P1].skills.extend(
        (SkillGrant(1, _SET_ZERO), SkillGrant(2, _ADD_TWO))
    )
    zero_rules = TurnPhaseRules(zero_runtime)
    zero_runtime.set_phase_context(1, P1, DRAW_PHASE)
    deck_before = zero_runtime.state.cards_in(DECK)
    zero_outcome = drive(zero_runtime, zero_rules.resolve_draw_phase(P1))
    assert zero_outcome == DrawPhaseOutcome(P1, 0, ())
    assert zero_runtime.state.hand(P1) == ()
    assert zero_runtime.state.cards_in(DECK) == deck_before

    invalid_runtime, _basic, invalid_recorder, _ids = _runtime({}, seats=(1, 2), triggers=book)
    invalid_runtime.state.players[P1].skills.append(SkillGrant(1, _SET_ONE))
    invalid_rules = TurnPhaseRules(invalid_runtime)
    invalid_runtime.set_phase_context(1, P1, DRAW_PHASE)
    before_state = invalid_runtime.state.snapshot()
    before_records = len(invalid_recorder.records)

    with pytest.raises(RuleViolation, match="SET 0 override"):
        drive(invalid_runtime, invalid_rules.resolve_draw_phase(P1))
    assert invalid_runtime.state.snapshot() == before_state
    assert len(invalid_recorder.records) == before_records


def test_draw_count_counterfactual_mutations_are_rejected_by_the_same_oracle() -> None:
    correct_set_zero = DrawCountObservation(
        deltas=(2,),
        set_zero=True,
        prohibited=False,
        actual=0,
    )
    assert _draw_count_violations(correct_set_zero) == set()
    generic_priority_order = replace(correct_set_zero, actual=2)
    assert _draw_count_violations(generic_priority_order) == {"DC1"}
    additive_without_floor = DrawCountObservation(
        deltas=(1, 1, -5),
        set_zero=False,
        prohibited=False,
        actual=-1,
    )
    assert _draw_count_violations(additive_without_floor) == {"DC1"}
    omission_zero = DrawCountObservation(
        deltas=(-2,),
        set_zero=False,
        prohibited=False,
        actual=2,
    )
    assert _draw_count_violations(omission_zero) == {"DC1"}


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
