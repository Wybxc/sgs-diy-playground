"""Independent conformance evidence for official-scope modifier queries."""

from __future__ import annotations

import ast
import importlib
import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from sgs.contracts.ids import PlayerId
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.experiment import evaluate_admission, load_candidate_catalog, load_ledger
from sgs.rules.domain import RuleContext, RuleQuery
from tests.test_standard_military_basic_rules import _runtime

P1, P2, P3, P4, P5, P6 = (PlayerId(index) for index in range(1, 7))
ROOT = Path(__file__).resolve().parents[1]
S0 = ROOT / "rulesets" / "standard-military" / "s0"
MAP_PATH = S0 / "review-map.candidate.json"

# Source-derived static constraints from the normalized mount/weapon tables.
OFFENSIVE_MOUNTS = frozenset({"赤兔", "大宛", "紫骍"})
DEFENSIVE_MOUNTS = frozenset({"的卢", "绝影", "爪黄飞电", "骅骝"})
WEAPON_RANGES = {
    "诸葛连弩": 1,
    "雌雄双股剑": 2,
    "青釭剑": 2,
    "寒冰剑": 2,
    "青龙偃月刀": 3,
    "丈八蛇矛": 3,
    "贯石斧": 3,
    "方天画戟": 4,
    "麒麟弓": 5,
    "古锭刀": 2,
    "朱雀羽扇": 4,
}


def _living_seats(state: GameState) -> tuple[PlayerId, ...]:
    return tuple(
        player.id
        for player in sorted(state.players.values(), key=lambda item: item.seat)
        if player.alive
    )


def _mounts(state: GameState, player: PlayerId) -> tuple[str, ...]:
    names = tuple(
        state.cards[card].name for card in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, player))
    )
    return tuple(name for name in names if name in OFFENSIVE_MOUNTS | DEFENSIVE_MOUNTS)


def _move_to_equipment(state: GameState, player: PlayerId, name: str) -> None:
    card = next(
        card_id
        for card_id in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card_id].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))


def _seat_distance(
    living: tuple[PlayerId, ...],
    source: PlayerId,
    target: PlayerId,
) -> int:
    if source == target:
        return 0
    source_index = living.index(source)
    target_index = living.index(target)
    difference = abs(source_index - target_index)
    return min(difference, len(living) - difference)


def _expected_directed_distance(
    living: tuple[PlayerId, ...],
    source: PlayerId,
    target: PlayerId,
    source_equipment: tuple[str, ...],
    target_equipment: tuple[str, ...],
) -> int:
    base = _seat_distance(living, source, target)
    offensive = -1 if any(name in OFFENSIVE_MOUNTS for name in source_equipment) else 0
    defensive = 1 if any(name in DEFENSIVE_MOUNTS for name in target_equipment) else 0
    return max(1, base + offensive + defensive)


@dataclass(frozen=True, slots=True)
class BaseDistanceObservation:
    living_seats: tuple[PlayerId, ...]
    source: PlayerId
    target: PlayerId
    observed_distance: int
    observed_reverse_distance: int


def _base_distance_violations(observation: BaseDistanceObservation) -> set[str]:
    expected = _seat_distance(observation.living_seats, observation.source, observation.target)
    reverse = _seat_distance(observation.living_seats, observation.target, observation.source)
    if len(set(observation.living_seats)) != len(observation.living_seats):
        return {"MS1"}
    violations: set[str] = set()
    if observation.observed_distance != expected:
        violations.add("MS1")
    if observation.observed_reverse_distance != reverse:
        violations.add("MS1")
    return violations


@dataclass(frozen=True, slots=True)
class DirectedDistanceObservation:
    living_seats: tuple[PlayerId, ...]
    source: PlayerId
    target: PlayerId
    source_equipment: tuple[str, ...]
    target_equipment: tuple[str, ...]
    observed_distance: int
    observed_reverse_distance: int


def _directed_distance_violations(observation: DirectedDistanceObservation) -> set[str]:
    expected = _expected_directed_distance(
        observation.living_seats,
        observation.source,
        observation.target,
        observation.source_equipment,
        observation.target_equipment,
    )
    expected_reverse = _expected_directed_distance(
        observation.living_seats,
        observation.target,
        observation.source,
        observation.target_equipment,
        observation.source_equipment,
    )
    violations: set[str] = set()
    if observation.observed_distance != expected:
        violations.add("MS2")
    if observation.observed_reverse_distance != expected_reverse:
        violations.add("MS2")
    return violations


@dataclass(frozen=True, slots=True)
class AttackRangeObservation:
    living_seats: tuple[PlayerId, ...]
    source: PlayerId
    target: PlayerId
    source_equipment: tuple[str, ...]
    target_equipment: tuple[str, ...]
    weapon: str | None
    observed_range: int
    observed_distance: int
    observed_in_range: bool


def _attack_range_violations(observation: AttackRangeObservation) -> set[str]:
    expected_range = 1 if observation.weapon is None else WEAPON_RANGES[observation.weapon]
    expected_distance = _expected_directed_distance(
        observation.living_seats,
        observation.source,
        observation.target,
        observation.source_equipment,
        observation.target_equipment,
    )
    violations: set[str] = set()
    if observation.observed_range != expected_range:
        violations.add("MS3")
    if observation.observed_distance != expected_distance:
        violations.add("MS3")
    if observation.observed_in_range is not (expected_distance <= expected_range):
        violations.add("MS3")
    return violations


@dataclass(frozen=True, slots=True)
class UseLimitObservation:
    base_slash: int | None
    base_wine: int | None
    base_peach: int | None
    crossbow_owner_slash: int | None
    crossbow_other_slash: int | None
    crossbow_owner_wine: int | None
    providerless_slash: int | None


def _use_limit_violations(observation: UseLimitObservation) -> set[str]:
    expected = UseLimitObservation(
        base_slash=1,
        base_wine=1,
        base_peach=None,
        crossbow_owner_slash=None,
        crossbow_other_slash=1,
        crossbow_owner_wine=1,
        providerless_slash=1,
    )
    return set() if observation == expected else {"MS4"}


def test_production_distance_uses_living_ring_directionality_and_floor() -> None:
    runtime, _rules, _recorder, _ids = _runtime({}, seats=(1, 2, 3, 4, 5, 6))
    state = runtime.state
    state.players[P3].alive = False
    query = RuleContext.wrap(runtime).queries
    living = _living_seats(state)

    base = BaseDistanceObservation(
        living_seats=living,
        source=P1,
        target=P4,
        observed_distance=query.distance(P1, P4),
        observed_reverse_distance=query.distance(P4, P1),
    )
    assert base.observed_distance == 2
    assert _base_distance_violations(base) == set()

    _move_to_equipment(state, P1, "赤兔")
    _move_to_equipment(state, P5, "的卢")
    before = state.snapshot()
    observations: list[DirectedDistanceObservation] = []
    for source in living:
        for target in living:
            if source == target:
                continue
            observations.append(
                DirectedDistanceObservation(
                    living_seats=living,
                    source=source,
                    target=target,
                    source_equipment=_mounts(state, source),
                    target_equipment=_mounts(state, target),
                    observed_distance=query.distance(source, target),
                    observed_reverse_distance=query.distance(target, source),
                )
            )
    assert all(_directed_distance_violations(item) == set() for item in observations)
    by_pair = {(item.source, item.target): item for item in observations}
    assert by_pair[(P1, P4)].observed_distance == 1
    assert by_pair[(P4, P1)].observed_distance == 2
    assert by_pair[(P1, P2)].observed_distance == 1
    assert by_pair[(P2, P5)].observed_distance == 3
    assert by_pair[(P5, P2)].observed_distance == 2
    assert state.snapshot() == before


def test_production_attack_ranges_and_use_limits_are_owner_scoped() -> None:
    observations: list[AttackRangeObservation] = []
    for weapon, expected_range in WEAPON_RANGES.items():
        runtime, _rules, _recorder, _ids = _runtime({}, seats=(1, 2, 3, 4))
        state = runtime.state
        _move_to_equipment(state, P1, weapon)
        _move_to_equipment(state, P1, "赤兔")
        _move_to_equipment(state, P3, "的卢")
        query = RuleContext.wrap(runtime).queries
        observation = AttackRangeObservation(
            living_seats=_living_seats(state),
            source=P1,
            target=P3,
            source_equipment=_mounts(state, P1),
            target_equipment=_mounts(state, P3),
            weapon=weapon,
            observed_range=query.attack_range(P1),
            observed_distance=query.distance(P1, P3),
            observed_in_range=query.in_attack_range(P1, P3),
        )
        assert observation.observed_range == expected_range
        assert _attack_range_violations(observation) == set()
        observations.append(observation)
    assert {item.weapon for item in observations} == set(WEAPON_RANGES)

    runtime, _rules, _recorder, _ids = _runtime({}, seats=(1, 2))
    state = runtime.state
    query = RuleContext.wrap(runtime).queries
    base_slash = query.use_limit(P1, "杀")
    base_wine = query.use_limit(P1, "酒")
    base_peach = query.use_limit(P1, "桃")
    _move_to_equipment(state, P1, "诸葛连弩")
    before = state.snapshot()
    limit_observation = UseLimitObservation(
        base_slash=base_slash,
        base_wine=base_wine,
        base_peach=base_peach,
        crossbow_owner_slash=query.use_limit(P1, "杀"),
        crossbow_other_slash=query.use_limit(P2, "杀"),
        crossbow_owner_wine=query.use_limit(P1, "酒"),
        providerless_slash=RuleQuery(state).use_limit(P1, "杀"),
    )
    assert _use_limit_violations(limit_observation) == set()
    assert state.snapshot() == before


def test_counterfactual_modifier_scope_mutations_are_rejected_by_same_oracles() -> None:
    living = (P1, P2, P4, P5, P6)
    base = BaseDistanceObservation(
        living_seats=living,
        source=P1,
        target=P4,
        observed_distance=2,
        observed_reverse_distance=2,
    )
    assert _base_distance_violations(base) == set()
    assert "MS1" in _base_distance_violations(replace(base, observed_distance=1))
    assert "MS1" in _base_distance_violations(replace(base, living_seats=(P1, P2, P3, P4, P5, P6)))

    directed = DirectedDistanceObservation(
        living_seats=living,
        source=P1,
        target=P4,
        source_equipment=("赤兔",),
        target_equipment=(),
        observed_distance=1,
        observed_reverse_distance=2,
    )
    assert _directed_distance_violations(directed) == set()
    assert "MS2" in _directed_distance_violations(
        replace(directed, target_equipment=("的卢",), observed_distance=1)
    )
    assert "MS2" in _directed_distance_violations(replace(directed, observed_distance=2))
    assert "MS2" in _directed_distance_violations(replace(directed, observed_distance=3))
    assert "MS2" in _directed_distance_violations(
        replace(
            directed,
            living_seats=(P1, P2, P4, P5, P6),
            source=P1,
            target=P2,
            source_equipment=("赤兔",),
            target_equipment=(),
            observed_distance=0,
            observed_reverse_distance=1,
        )
    )

    attack = AttackRangeObservation(
        living_seats=(P1, P2, P3, P4),
        source=P1,
        target=P3,
        source_equipment=("赤兔",),
        target_equipment=("的卢",),
        weapon="麒麟弓",
        observed_range=5,
        observed_distance=2,
        observed_in_range=True,
    )
    assert _attack_range_violations(attack) == set()
    assert "MS3" in _attack_range_violations(replace(attack, observed_range=1))
    assert "MS3" in _attack_range_violations(replace(attack, observed_distance=3))
    assert "MS3" in _attack_range_violations(replace(attack, observed_in_range=False))

    limits = UseLimitObservation(
        base_slash=1,
        base_wine=1,
        base_peach=None,
        crossbow_owner_slash=None,
        crossbow_other_slash=1,
        crossbow_owner_wine=1,
        providerless_slash=1,
    )
    assert _use_limit_violations(limits) == set()
    assert "MS4" in _use_limit_violations(replace(limits, crossbow_owner_slash=0))
    assert "MS4" in _use_limit_violations(replace(limits, crossbow_other_slash=None))
    assert "MS4" in _use_limit_violations(replace(limits, crossbow_owner_wine=None))


def _test_nodes() -> set[str]:
    nodes: set[str] = set()
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                nodes.add(f"tests/{path.name}::{node.name}")
    return nodes


def test_modifier_scope_evidence_is_linked_and_admission_stays_blocked() -> None:
    data = json.loads(MAP_PATH.read_text(encoding="utf-8"))
    review = next(
        item for item in data["reviews"] if item["id"] == "review.modifier-scope-evidence"
    )
    assert review["obligation"] == "modifier:official-keys-and-scope"
    assert review["source_locator"].startswith(f"{data['baseline']} sn=110")
    verification = review["evidence_verification"]
    assert verification["test_module"] == "tests/test_s0_modifier_scope_evidence.py"
    assert {item["id"] for item in review["independent_expectations"]} == {
        "MS1",
        "MS2",
        "MS3",
        "MS4",
    }
    assert {item["id"] for item in review["counterfactual_mutations"]} == {
        "MSM1",
        "MSM2",
        "MSM3",
        "MSM4",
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
