"""Independent conformance evidence for official modifier-key formulas and scopes.

The expected values below are derived from the selected historical definitions
in ``bahamut-2018.3-16 sn=110`` and the basic-card/equipment clauses without
calling the production numeric resolver. Production queries are exercised
through real ``RuleContext``/``RuleQuery`` and temporary rule effects.
"""

from __future__ import annotations

import ast
import importlib
import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest

from sgs.contracts.ids import PlayerId, SkillId
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.experiment import evaluate_admission, load_candidate_catalog, load_ledger
from sgs.rules.domain import (
    UNLIMITED_ATTACK_RANGE,
    RuleEffectEvent,
    RuleEffectUntil,
    RuleViolation,
)
from sgs.rules.sdk import (
    ContentRegistry,
    ExtensionPackage,
    General,
    ModifierOp,
    ModifierSpec,
    RuleBook,
    Skill,
)
from tests.helpers import drive
from tests.test_standard_military_basic_rules import _runtime

ROOT = Path(__file__).resolve().parents[1]
S0 = ROOT / "rulesets" / "standard-military" / "s0"
MAP_PATH = S0 / "review-map.candidate.json"

P1, P2, P3, P4 = (PlayerId(index) for index in range(1, 5))


class _DistanceAdd(General):
    id = "test.official-modifier-keys.distance-add"
    name = "distance-add"
    faction = "test"
    max_health = 4
    skill = Skill("距离加一", id=SkillId("test.official-modifier-keys.distance-add/skill"))

    @skill.modifier()
    def modifier() -> ModifierSpec:
        return ModifierSpec("distance", 10, 0, ModifierOp.ADD, 1, "测试：距离 +1")


class _DistanceOverride(General):
    id = "test.official-modifier-keys.distance-override"
    name = "distance-override"
    faction = "test"
    max_health = 4
    skill = Skill("距离视为二", id=SkillId("test.official-modifier-keys.distance-override/skill"))

    @skill.modifier()
    def modifier() -> ModifierSpec:
        return ModifierSpec("distance", 0, 0, ModifierOp.SET, 2, "测试：距离视为 2")


class _DistanceProhibit(General):
    id = "test.official-modifier-keys.distance-prohibit"
    name = "distance-prohibit"
    faction = "test"
    max_health = 4
    skill = Skill("禁止距离", id=SkillId("test.official-modifier-keys.distance-prohibit/skill"))

    @skill.modifier()
    def modifier() -> ModifierSpec:
        return ModifierSpec("distance", 0, 0, ModifierOp.PROHIBIT, 0, "测试：禁止距离查询")


class _RangeAdd(General):
    id = "test.official-modifier-keys.range-add"
    name = "range-add"
    faction = "test"
    max_health = 4
    skill = Skill("范围加一", id=SkillId("test.official-modifier-keys.range-add/skill"))

    @skill.modifier()
    def modifier() -> ModifierSpec:
        return ModifierSpec("attack_range", 10, 0, ModifierOp.ADD, 1, "测试：攻击范围 +1")


class _RangePenalty(General):
    id = "test.official-modifier-keys.range-penalty"
    name = "range-penalty"
    faction = "test"
    max_health = 4
    skill = Skill("范围减五", id=SkillId("test.official-modifier-keys.range-penalty/skill"))

    @skill.modifier()
    def modifier() -> ModifierSpec:
        return ModifierSpec("attack_range", 10, 0, ModifierOp.ADD, -5, "测试：攻击范围 -5")


class _RangeUnlimited(General):
    id = "test.official-modifier-keys.range-unlimited"
    name = "range-unlimited"
    faction = "test"
    max_health = 4
    skill = Skill("范围无限", id=SkillId("test.official-modifier-keys.range-unlimited/skill"))

    @skill.modifier()
    def modifier() -> ModifierSpec:
        return ModifierSpec("attack_range", 0, 0, ModifierOp.UNLIMITED, 0, "测试：攻击范围无限")


class _RangeInvalidSet(General):
    id = "test.official-modifier-keys.range-invalid-set"
    name = "range-invalid-set"
    faction = "test"
    max_health = 4
    skill = Skill("非法范围覆盖", id=SkillId("test.official-modifier-keys.range-invalid-set/skill"))

    @skill.modifier()
    def modifier() -> ModifierSpec:
        return ModifierSpec("attack_range", 0, 0, ModifierOp.SET, 3, "测试：范围不支持的 SET")


class _StrikeAdd(General):
    id = "test.official-modifier-keys.strike-add"
    name = "strike-add"
    faction = "test"
    max_health = 4
    skill = Skill("杀次数加一", id=SkillId("test.official-modifier-keys.strike-add/skill"))

    @skill.modifier()
    def modifier() -> ModifierSpec:
        return ModifierSpec("strike_limit", 10, 0, ModifierOp.ADD, 1, "测试：杀次数 +1")


class _StrikeProhibit(General):
    id = "test.official-modifier-keys.strike-prohibit"
    name = "strike-prohibit"
    faction = "test"
    max_health = 4
    skill = Skill("禁止杀", id=SkillId("test.official-modifier-keys.strike-prohibit/skill"))

    @skill.modifier()
    def modifier() -> ModifierSpec:
        return ModifierSpec("strike_limit", 0, 0, ModifierOp.PROHIBIT, 0, "测试：禁止使用杀")


_ALL_CLASSES = (
    _DistanceAdd,
    _DistanceOverride,
    _DistanceProhibit,
    _RangeAdd,
    _RangePenalty,
    _RangeUnlimited,
    _RangeInvalidSet,
    _StrikeAdd,
    _StrikeProhibit,
)


def _book() -> RuleBook:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.official-modifier-keys",
            version="1",
            generals=_ALL_CLASSES,
        ),
        digest="a" * 64,
    )
    return RuleBook(registry.resolve())


def _runtime_with_book() -> tuple[Any, Any, Any]:
    runtime, rules, recorder, _ids = _runtime({}, seats=(1, 2, 3, 4), triggers=_book())
    return runtime, rules, recorder


def _grant(runtime: Any, player: PlayerId, instance: int, class_: type[General]) -> None:
    skill = class_.__dict__["skill"]
    runtime.state.players[player].skills.append(SkillGrant(instance, skill.id))


def _equip(runtime: Any, player: PlayerId, name: str) -> None:
    state = runtime.state
    card = next(
        card_id
        for card_id in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card_id].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))


def _apply_temp(
    runtime: Any,
    rules: Any,
    subject: PlayerId,
    modifier: ModifierSpec,
    *,
    source: str,
    until: str = "test.official-modifier-keys.end",
) -> Any:
    return drive(
        runtime,
        rules.context.apply_rule_effect(
            source=source,
            subject=subject,
            modifier=modifier,
            until=RuleEffectUntil(until, subject=subject),
        ),
    )


def _revoke(runtime: Any, rules: Any, effect: Any) -> None:
    drive(runtime, rules.context.revoke_rule_effect(effect))


# -- Source-derived formulas (must not call production query helpers) -------


def _distance_formula(ring_base: int, deltas: tuple[int, ...], override: int | None = None) -> int:
    if override is not None:
        return max(0, override)
    return max(1, ring_base + sum(deltas))


def _attack_range_formula(
    printed: int, deltas: tuple[int, ...] = (), *, unlimited: bool = False
) -> int | None:
    if unlimited:
        return None
    return max(1, printed + sum(deltas))


def _hand_limit_formula(
    health: int,
    *,
    base_override: int | None = None,
    deltas: tuple[int, ...] = (),
    final_override: int | None = None,
) -> int:
    if final_override is not None:
        return max(0, final_override)
    initial = health if base_override is None else base_override
    return max(0, initial + sum(deltas))


def _draw_count_formula(deltas: tuple[int, ...] = (), *, set_zero: bool = False) -> int:
    if set_zero:
        return 0
    return max(0, 2 + sum(deltas))


def _use_limit_formula(
    deltas: tuple[int, ...] = (), *, unlimited: bool = False, prohibited: bool = False
) -> int | None:
    if prohibited:
        return 0
    if unlimited:
        return None
    return max(0, 1 + sum(deltas))


def _trick_limit_formula(
    deltas: tuple[int, ...] = (), *, no_limit_override: bool = False
) -> int | None:
    if no_limit_override:
        return None
    value = max(0, 1 + sum(deltas))
    return None if value <= 0 else value


@dataclass(frozen=True, slots=True)
class OfficialKeyObservation:
    distance_circle_floor: int
    distance_override_ignores_add: int
    distance_add_after_mount_floor: int
    distance_self: int
    attack_range_base: int
    attack_range_weapon_add: int
    attack_range_penalty_floor: int
    attack_range_unlimited_all_others: bool
    attack_range_unlimited_self: bool
    hand_limit_base_add: int
    hand_limit_base_override_add: int
    hand_limit_final_override_add: int
    hand_limit_floor: int
    draw_count_add: int
    draw_count_zero_override: int
    use_limit_add: int
    use_limit_unlimited: None
    use_limit_prohibited: int
    trick_limit_override_add: None
    temp_scope_subject_only: bool
    queries_read_only: bool


def _violations(observation: OfficialKeyObservation) -> set[str]:
    violations: set[str] = set()
    # Distance: base 2 with 赤兔(-1) and 的卢(+1); additive test is adjacent
    # base 1 + 赤兔(-1) + skill(+1), which must floor only after summing.
    if observation.distance_circle_floor != _distance_formula(2, (-1, 1)):
        violations.add("OK1")
    if observation.distance_override_ignores_add != _distance_formula(2, (-1, 1, 1), 2):
        violations.add("OK1")
    if observation.distance_add_after_mount_floor != _distance_formula(1, (-1, 1)):
        violations.add("OK1")
    if observation.distance_add_after_mount_floor == _distance_formula(1, (-1, 1)) + 1:
        violations.add("OK1")
    if observation.distance_self != 0:
        violations.add("OK1")

    if observation.attack_range_base != _attack_range_formula(1):
        violations.add("OK2")
    if observation.attack_range_weapon_add != _attack_range_formula(5, (1,)):
        violations.add("OK2")
    if observation.attack_range_penalty_floor != _attack_range_formula(5, (-5,)):
        violations.add("OK2")
    if observation.attack_range_unlimited_all_others is not True:
        violations.add("OK2")
    if observation.attack_range_unlimited_self is not False:
        violations.add("OK2")

    if observation.hand_limit_base_add != _hand_limit_formula(3, deltas=(2,)):
        violations.add("OK3")
    if observation.hand_limit_base_override_add != _hand_limit_formula(
        3, base_override=2, deltas=(2,)
    ):
        violations.add("OK3")
    if observation.hand_limit_final_override_add != _hand_limit_formula(
        3, base_override=2, deltas=(2,), final_override=1
    ):
        violations.add("OK3")
    if observation.hand_limit_floor != _hand_limit_formula(3, base_override=2, deltas=(2, -9)):
        violations.add("OK3")

    if observation.draw_count_add != _draw_count_formula((2,)):
        violations.add("OK4")
    if observation.draw_count_zero_override != _draw_count_formula((2,), set_zero=True):
        violations.add("OK4")

    if observation.use_limit_add != _use_limit_formula((1,)):
        violations.add("OK5")
    if observation.use_limit_unlimited != _use_limit_formula((1,), unlimited=True):
        violations.add("OK5")
    if observation.use_limit_prohibited != _use_limit_formula((1,), prohibited=True):
        violations.add("OK5")

    if observation.trick_limit_override_add != _trick_limit_formula((1,), no_limit_override=True):
        violations.add("OK6")
    if observation.temp_scope_subject_only is not True:
        violations.add("OK7")
    if observation.queries_read_only is not True:
        violations.add("OK8")
    return violations


def _exercise_official_key_observation() -> OfficialKeyObservation:
    runtime, rules, recorder = _runtime_with_book()
    state = runtime.state
    query = rules.context.queries
    _equip(runtime, P1, "赤兔")
    _equip(runtime, P3, "的卢")
    distance_circle_floor = query.distance(P1, P3)
    _grant(runtime, P1, 1, _DistanceAdd)
    _grant(runtime, P1, 2, _DistanceOverride)
    distance_override_ignores_add = query.distance(P1, P3)
    runtime.revoke_skill(P1, 2, reason="test remove distance override")
    runtime.revoke_skill(P1, 1, reason="test remove distance add")
    _grant(runtime, P1, 3, _DistanceProhibit)
    with pytest.raises(RuleViolation, match="prohibited"):
        query.distance(P1, P3)
    runtime.revoke_skill(P1, 3, reason="test remove distance prohibition")
    _grant(runtime, P1, 4, _DistanceAdd)
    distance_add_after_mount_floor = query.distance(P1, P2)
    distance_self = query.distance(P1, P1)

    runtime2, rules2, _recorder2 = _runtime_with_book()
    query2 = rules2.context.queries
    attack_range_base = query2.attack_range(P1)
    _equip(runtime2, P1, "麒麟弓")
    _grant(runtime2, P1, 1, _RangeAdd)
    attack_range_weapon_add = query2.attack_range(P1)
    runtime2.revoke_skill(P1, 1, reason="test remove range add")
    _grant(runtime2, P1, 2, _RangePenalty)
    attack_range_penalty_floor = query2.attack_range(P1)
    runtime2.revoke_skill(P1, 2, reason="test remove range penalty")
    _grant(runtime2, P1, 3, _RangeUnlimited)
    _grant(runtime2, P1, 4, _RangeAdd)
    attack_range_unlimited_all_others = all(
        query2.in_attack_range(P1, target) for target in (P2, P3, P4)
    )
    attack_range_unlimited_self = query2.in_attack_range(P1, P1)
    assert query2.attack_range(P1) == UNLIMITED_ATTACK_RANGE

    runtime3, rules3, _recorder3 = _runtime_with_book()
    query3 = rules3.context.queries
    runtime3.state.players[P1].health = 3
    add_effect = _apply_temp(
        runtime3,
        rules3,
        P1,
        ModifierSpec("hand_limit", 0, 0, ModifierOp.ADD, 2, "测试：手牌上限 +2"),
        source="test.hand-limit.add",
        until="test.hand-limit.base",
    )
    hand_limit_base_add = query3.hand_limit(P1)
    base_override = _apply_temp(
        runtime3,
        rules3,
        P1,
        ModifierSpec("hand_limit", 5, 0, ModifierOp.SET_BASE, 2, "测试：手牌上限为 2"),
        source="test.hand-limit.base",
        until="test.hand-limit.final",
    )
    hand_limit_base_override_add = query3.hand_limit(P1)
    final_override = _apply_temp(
        runtime3,
        rules3,
        P1,
        ModifierSpec("hand_limit", 10, 0, ModifierOp.SET, 1, "测试：手牌上限视为 1"),
        source="test.hand-limit.final",
        until="test.hand-limit.never",
    )
    hand_limit_final_override_add = query3.hand_limit(P1)
    _revoke(runtime3, rules3, final_override)
    floor_effect = _apply_temp(
        runtime3,
        rules3,
        P1,
        ModifierSpec("hand_limit", 20, 0, ModifierOp.ADD, -9, "测试：手牌上限减九"),
        source="test.hand-limit.floor",
        until="test.hand-limit.never",
    )
    hand_limit_floor = query3.hand_limit(P1)
    _revoke(runtime3, rules3, floor_effect)
    _revoke(runtime3, rules3, base_override)
    _revoke(runtime3, rules3, add_effect)

    runtime4, rules4, _recorder4 = _runtime_with_book()
    query4 = rules4.context.queries
    draw_add = _apply_temp(
        runtime4,
        rules4,
        P1,
        ModifierSpec("draw_count", 0, 0, ModifierOp.ADD, 2, "测试：额定摸牌数 +2"),
        source="test.draw.add",
        until="test.draw.end",
    )
    draw_count_add = query4.draw_count(P1)
    draw_zero = _apply_temp(
        runtime4,
        rules4,
        P1,
        ModifierSpec("draw_count", 5, 0, ModifierOp.SET, 0, "测试：额定摸牌数改为 0"),
        source="test.draw.zero",
    )
    draw_count_zero_override = query4.draw_count(P1)
    _revoke(runtime4, rules4, draw_zero)
    _revoke(runtime4, rules4, draw_add)

    runtime5, rules5, _recorder5 = _runtime_with_book()
    query5 = rules5.context.queries
    _grant(runtime5, P1, 1, _StrikeAdd)
    use_limit_add = query5.use_limit(P1, "杀")
    strike_unlimited = _apply_temp(
        runtime5,
        rules5,
        P1,
        ModifierSpec("strike_limit", 50, 0, ModifierOp.UNLIMITED, 0, "测试：杀不限次数"),
        source="test.strike.unlimited",
    )
    use_limit_unlimited = query5.use_limit(P1, "杀")
    _revoke(runtime5, rules5, strike_unlimited)
    _grant(runtime5, P1, 2, _StrikeProhibit)
    use_limit_prohibited = query5.use_limit(P1, "杀")

    runtime6, rules6, _recorder6 = _runtime_with_book()
    query6 = rules6.context.queries
    _apply_temp(
        runtime6,
        rules6,
        P1,
        ModifierSpec("trick_distance_limit", 0, 0, ModifierOp.SET, 0, "测试：锦囊无距离限制"),
        source="test.trick.zero",
    )
    _apply_temp(
        runtime6,
        rules6,
        P1,
        ModifierSpec("trick_distance_limit", 20, 0, ModifierOp.ADD, 1, "测试：锦囊距离 +1"),
        source="test.trick.add",
    )
    trick_limit_override_add = query6.trick_distance_limit(P1, "顺手牵羊")

    runtime7, rules7, _recorder7 = _runtime_with_book()
    query7 = rules7.context.queries
    scoped = _apply_temp(
        runtime7,
        rules7,
        P2,
        ModifierSpec("draw_count", 0, 0, ModifierOp.ADD, 1, "测试：仅 P2 +1"),
        source="test.scope",
    )
    temp_scope_subject_only = (
        query7.draw_count(P2) == 3 and query7.draw_count(P1) == 2 and query7.hand_limit(P3) == 4
    )
    _revoke(runtime7, rules7, scoped)

    runtime8, rules8, recorder8 = _runtime_with_book()
    _grant(runtime8, P1, 1, _DistanceAdd)
    _grant(runtime8, P1, 2, _StrikeAdd)
    _equip(runtime8, P1, "麒麟弓")
    before_state = runtime8.state.snapshot()
    before_records = len(recorder8.records)
    _ = (
        rules8.context.queries.distance(P1, P3),
        rules8.context.queries.attack_range(P1),
        rules8.context.queries.hand_limit(P1),
        rules8.context.queries.draw_count(P1),
        rules8.context.queries.use_limit(P1, "杀"),
        rules8.context.queries.trick_distance_limit(P1, "顺手牵羊"),
        rules8.context.queries.slash_evade_count(P1),
        rules8.context.queries.duel_slash_count(P1),
    )
    queries_read_only = (
        runtime8.state.snapshot() == before_state and len(recorder8.records) == before_records
    )

    del runtime, rules, recorder, state
    del runtime2, rules2
    del runtime3, rules3
    del runtime4, rules4
    del runtime5, rules5
    del runtime6, rules6
    del runtime7, rules7
    del runtime8, rules8

    return OfficialKeyObservation(
        distance_circle_floor=distance_circle_floor,
        distance_override_ignores_add=distance_override_ignores_add,
        distance_add_after_mount_floor=distance_add_after_mount_floor,
        distance_self=distance_self,
        attack_range_base=attack_range_base,
        attack_range_weapon_add=attack_range_weapon_add,
        attack_range_penalty_floor=attack_range_penalty_floor,
        attack_range_unlimited_all_others=attack_range_unlimited_all_others,
        attack_range_unlimited_self=attack_range_unlimited_self,
        hand_limit_base_add=hand_limit_base_add,
        hand_limit_base_override_add=hand_limit_base_override_add,
        hand_limit_final_override_add=hand_limit_final_override_add,
        hand_limit_floor=hand_limit_floor,
        draw_count_add=draw_count_add,
        draw_count_zero_override=draw_count_zero_override,
        use_limit_add=use_limit_add,
        use_limit_unlimited=use_limit_unlimited,
        use_limit_prohibited=use_limit_prohibited,
        trick_limit_override_add=trick_limit_override_add,
        temp_scope_subject_only=temp_scope_subject_only,
        queries_read_only=queries_read_only,
    )


def test_production_official_modifier_key_formulas_match_source_oracle() -> None:
    observation = _exercise_official_key_observation()
    assert _violations(observation) == set()


def test_counterfactual_official_modifier_mutations_are_rejected_by_same_oracle() -> None:
    base = _exercise_official_key_observation()
    assert _violations(base) == set()
    mutations = (
        (replace(base, distance_override_ignores_add=3), {"OK1"}),
        (replace(base, distance_add_after_mount_floor=2), {"OK1"}),
        (replace(base, attack_range_weapon_add=5), {"OK2"}),
        (replace(base, attack_range_unlimited_self=True), {"OK2"}),
        (replace(base, hand_limit_final_override_add=4), {"OK3"}),
        (replace(base, hand_limit_floor=-1), {"OK3"}),
        (replace(base, draw_count_zero_override=2), {"OK4"}),
        (replace(base, use_limit_prohibited=1), {"OK5"}),
        (replace(base, trick_limit_override_add=1), {"OK6"}),
        (replace(base, temp_scope_subject_only=False), {"OK7"}),
        (replace(base, queries_read_only=False), {"OK8"}),
    )
    for mutated, expected in mutations:
        assert _violations(mutated) == expected


def test_unsupported_operator_bad_override_and_temporary_lifetime_fail_closed() -> None:
    runtime, rules, recorder = _runtime_with_book()
    state = runtime.state
    _grant(runtime, P1, 1, _RangeInvalidSet)
    before = state.snapshot()
    before_records = len(recorder.records)
    with pytest.raises(RuleViolation, match="attack_range does not support"):
        rules.context.queries.attack_range(P1)
    assert state.snapshot() == before
    assert len(recorder.records) == before_records
    runtime.revoke_skill(P1, 1, reason="test invalid range form")

    effect = _apply_temp(
        runtime,
        rules,
        P1,
        ModifierSpec("draw_count", 0, 0, ModifierOp.SET, 1, "测试：非零摸牌覆盖"),
        source="test.invalid-draw",
    )
    before_bad = state.snapshot()
    before_bad_records = len(recorder.records)
    with pytest.raises(RuleViolation, match="SET 0 override"):
        rules.context.queries.draw_count(P1)
    assert state.snapshot() == before_bad
    assert len(recorder.records) == before_bad_records
    _revoke(runtime, rules, effect)

    expiring = _apply_temp(
        runtime,
        rules,
        P2,
        ModifierSpec("slash_evade_count", 0, 0, ModifierOp.ADD, 1, "测试：临时闪需求 +1"),
        source="test.expiring",
        until="test.official-modifier-keys.expire",
    )
    assert rules.context.queries.slash_evade_count(P2) == 2
    assert rules.context.queries.slash_evade_count(P1) == 1
    revoked = drive(
        runtime,
        rules.context.signal_rule_event(
            RuleEffectEvent("test.official-modifier-keys.expire", subject=P2)
        ),
    )
    assert revoked == (expiring,)
    assert rules.context.queries.slash_evade_count(P2) == 1


def test_official_key_evidence_is_linked_and_gate_stays_blocked() -> None:
    data = json.loads(MAP_PATH.read_text(encoding="utf-8"))
    review = next(item for item in data["reviews"] if item["id"] == "review.official-modifier-keys")
    assert review["obligation"] == "modifier:official-keys-and-scope"
    verification = review["evidence_verification"]
    assert verification["test_module"] == "tests/test_s0_official_modifier_keys_evidence.py"
    assert {item["id"] for item in review["independent_expectations"]} == {
        "OK1",
        "OK2",
        "OK3",
        "OK4",
        "OK5",
        "OK6",
        "OK7",
        "OK8",
    }
    assert {item["id"] for item in review["counterfactual_mutations"]} == {
        "OKM1",
        "OKM2",
        "OKM3",
        "OKM4",
        "OKM5",
        "OKM6",
        "OKM7",
        "OKM8",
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
    assert (report.required, report.covered) == (131, 0)


def _test_nodes() -> set[str]:
    nodes: set[str] = set()
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                nodes.add(f"tests/{path.name}::{node.name}")
    return nodes
