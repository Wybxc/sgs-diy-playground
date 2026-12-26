"""Independent evidence for denial precedence in supported numeric modifiers.

The historical conflict principle gives a negative/denial effect precedence
over an affirmative one. This narrow evidence binds canonical contribution
ordering, production query/action-space results, read-only evaluation, and
restoration after removing the prohibition to one oracle; it does not claim the
complete official modifier table or same-timing source priority hierarchy.
"""

from __future__ import annotations

import ast
import importlib
import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from sgs.contracts.ids import PlayerId, SkillId
from sgs.engine.state import SkillGrant
from sgs.experiment import evaluate_admission, load_candidate_catalog, load_ledger
from sgs.rules.sdk import (
    ContentRegistry,
    ExtensionPackage,
    General,
    ModifierOp,
    ModifierSpec,
    RuleBook,
    Skill,
)
from sgs.rules.standard_military.actions import generate_play_actions
from sgs.rules.standard_military.basic import SLASH
from sgs.rules.standard_military.usage import UseCardRequest
from tests.helpers import enter_play
from tests.test_standard_military_basic_rules import _runtime

ROOT = Path(__file__).resolve().parents[1]
S0 = ROOT / "rulesets" / "standard-military" / "s0"
REVIEW_MAP = S0 / "review-map.candidate.json"

P1, P2 = PlayerId(1), PlayerId(2)
STRIKE_LIMIT_KEY = "strike_limit"
DRAW_COUNT_KEY = "draw_count"
DENIAL_REASON = "测试：禁止该操作"
DENY = SkillId("test.s0-modifier-denial.deny")
POSITIVE = SkillId("test.s0-modifier-denial.positive")


class _Bystander(General):
    id = "test.s0-modifier-denial.bystander"
    name = "bystander"
    faction = "test"
    max_health = 4


class _Deny(General):
    id = "test.s0-modifier-denial.deny"
    name = "deny"
    faction = "test"
    max_health = 4

    deny_skill = Skill("禁止", id=DENY)

    @deny_skill.modifier()
    def deny() -> tuple[ModifierSpec, ...]:
        return (
            ModifierSpec(
                key=STRIKE_LIMIT_KEY,
                layer=0,
                priority=0,
                op=ModifierOp.PROHIBIT,
                value=0,
                reason=DENIAL_REASON,
            ),
            ModifierSpec(
                key=DRAW_COUNT_KEY,
                layer=0,
                priority=0,
                op=ModifierOp.PROHIBIT,
                value=0,
                reason=DENIAL_REASON,
            ),
        )


class _Positive(General):
    id = "test.s0-modifier-denial.positive"
    name = "positive"
    faction = "test"
    max_health = 4

    positive_skill = Skill("数值修正", id=POSITIVE)

    @positive_skill.modifier()
    def positive() -> tuple[ModifierSpec, ...]:
        return (
            ModifierSpec(
                key=STRIKE_LIMIT_KEY,
                layer=5,
                priority=100,
                op=ModifierOp.SET,
                value=9,
                reason="测试：提高次数上限",
            ),
            ModifierSpec(
                key=DRAW_COUNT_KEY,
                layer=5,
                priority=100,
                op=ModifierOp.ADD,
                value=9,
                reason="测试：增加摸牌数",
            ),
        )


def _book() -> RuleBook:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-modifier-denial-evidence",
            version="1",
            generals=(_Deny, _Positive, _Bystander),
        ),
        digest="c" * 64,
    )
    return RuleBook(registry.resolve())


@dataclass(frozen=True, slots=True)
class ModifierDenialObservation:
    strike_forbidden: tuple[str, ...]
    draw_forbidden: tuple[str, ...]
    strike_contributions: tuple[tuple[str, str, int, int], ...]
    draw_contributions: tuple[tuple[str, str, int, int], ...]
    effective_strike_limit: int | None
    effective_draw_count: int
    legal_slash_options: int
    queries_read_only: bool
    restored_forbidden: bool
    restored_strike_limit: int | None
    restored_draw_count: int
    restored_legal_slash_options: int


def _modifier_denial_violations(observation: ModifierDenialObservation) -> set[str]:
    violations: set[str] = set()
    if observation.strike_forbidden != (DENIAL_REASON,) or observation.draw_forbidden != (
        DENIAL_REASON,
    ):
        violations.add("MD1")
    if (
        observation.effective_strike_limit != 0
        or observation.effective_draw_count != 0
        or observation.legal_slash_options != 0
    ):
        violations.add("MD2")
    expected_strike_order = (
        (str(DENY), ModifierOp.PROHIBIT.name, 0, 0),
        (str(POSITIVE), ModifierOp.SET.name, 5, 100),
    )
    expected_draw_order = (
        (str(DENY), ModifierOp.PROHIBIT.name, 0, 0),
        (str(POSITIVE), ModifierOp.ADD.name, 5, 100),
    )
    if (
        observation.strike_contributions != expected_strike_order
        or observation.draw_contributions != expected_draw_order
    ):
        violations.add("MD3")
    if (
        not observation.queries_read_only
        or observation.restored_forbidden
        or observation.restored_strike_limit != 9
        or observation.restored_draw_count != 11
        or observation.restored_legal_slash_options != 1
    ):
        violations.add("MD4")
    return violations


def _contributions(result: Any) -> tuple[tuple[str, str, int, int], ...]:
    return tuple(
        (str(item.skill), item.op.name, int(item.layer), int(item.priority))
        for item in result.contributions
    )


def test_production_modifier_denial_obeys_independent_precedence_oracle() -> None:
    book = _book()
    runtime, rules, recorder, _ids = _runtime(
        {1: (SLASH,)},
        seats=(1, 2),
        triggers=book,
    )
    state = runtime.state
    # Deliberately insert the affirmative grant before the prohibition.
    state.players[P1].skills.extend((SkillGrant(2, POSITIVE), SkillGrant(1, DENY)))
    enter_play(runtime, P1, 1)
    before_snapshot = state.snapshot()
    before_records = len(recorder.records)

    strike = book.query_modifier(STRIKE_LIMIT_KEY, 1, state, subject=P1)
    draw = book.query_modifier(DRAW_COUNT_KEY, 2, state, subject=P1)
    effective_strike = rules.context.queries.use_limit(P1, "杀")
    effective_draw = rules.context.queries.draw_count(P1)
    actions = tuple(generate_play_actions(rules, P1).iter_actions())
    legal_slashes = sum(
        1 for action in actions if isinstance(action, UseCardRequest) and action.name == SLASH
    )
    queries_read_only = (
        state.snapshot() == before_snapshot and len(recorder.records) == before_records
    )

    runtime.revoke_skill(P1, 1, reason="证据：移除禁止来源")
    restored_strike_result = book.query_modifier(STRIKE_LIMIT_KEY, 1, state, subject=P1)
    restored_strike = rules.context.queries.use_limit(P1, "杀")
    restored_draw = rules.context.queries.draw_count(P1)
    restored_actions = tuple(generate_play_actions(rules, P1).iter_actions())
    restored_slashes = sum(
        1
        for action in restored_actions
        if isinstance(action, UseCardRequest) and action.name == SLASH
    )
    observation = ModifierDenialObservation(
        strike_forbidden=strike.forbidden,
        draw_forbidden=draw.forbidden,
        strike_contributions=_contributions(strike),
        draw_contributions=_contributions(draw),
        effective_strike_limit=effective_strike,
        effective_draw_count=effective_draw,
        legal_slash_options=legal_slashes,
        queries_read_only=queries_read_only,
        restored_forbidden=bool(restored_strike_result.forbidden),
        restored_strike_limit=restored_strike,
        restored_draw_count=restored_draw,
        restored_legal_slash_options=restored_slashes,
    )

    assert _modifier_denial_violations(observation) == set()
    assert state.invariant_violations() == []


def test_modifier_denial_counterfactual_mutations_fail_same_oracle() -> None:
    correct = ModifierDenialObservation(
        strike_forbidden=(DENIAL_REASON,),
        draw_forbidden=(DENIAL_REASON,),
        strike_contributions=(
            (str(DENY), ModifierOp.PROHIBIT.name, 0, 0),
            (str(POSITIVE), ModifierOp.SET.name, 5, 100),
        ),
        draw_contributions=(
            (str(DENY), ModifierOp.PROHIBIT.name, 0, 0),
            (str(POSITIVE), ModifierOp.ADD.name, 5, 100),
        ),
        effective_strike_limit=0,
        effective_draw_count=0,
        legal_slash_options=0,
        queries_read_only=True,
        restored_forbidden=False,
        restored_strike_limit=9,
        restored_draw_count=11,
        restored_legal_slash_options=1,
    )
    assert _modifier_denial_violations(correct) == set()

    permit_overrides = replace(
        correct,
        strike_forbidden=(),
        draw_forbidden=(),
        effective_strike_limit=9,
        effective_draw_count=11,
        legal_slash_options=1,
    )
    assert {"MD1", "MD2"} <= _modifier_denial_violations(permit_overrides)
    provider_ignores_deny = replace(
        correct,
        effective_strike_limit=9,
        effective_draw_count=11,
        legal_slash_options=1,
    )
    assert "MD2" in _modifier_denial_violations(provider_ignores_deny)
    insertion_order_used = replace(
        correct,
        strike_contributions=tuple(reversed(correct.strike_contributions)),
    )
    assert "MD3" in _modifier_denial_violations(insertion_order_used)
    mutating_or_sticky = replace(
        correct,
        queries_read_only=False,
        restored_forbidden=True,
        restored_strike_limit=0,
        restored_draw_count=0,
        restored_legal_slash_options=0,
    )
    assert "MD4" in _modifier_denial_violations(mutating_or_sticky)


def test_modifier_denial_evidence_is_linked_and_admission_stays_blocked() -> None:
    data = json.loads(REVIEW_MAP.read_text(encoding="utf-8"))
    review = next(
        item for item in data["reviews"] if item["id"] == "review.modifier-denial-precedence"
    )
    assert review["obligation"] == "modifier:composition-and-conflict"
    assert review["status"] == "pass_narrow"
    assert review["source_locator"].startswith(f"{data['baseline']} sn=112")
    assert {item["id"] for item in review["independent_expectations"]} == {
        "MD1",
        "MD2",
        "MD3",
        "MD4",
    }
    assert {item["id"] for item in review["counterfactual_mutations"]} == {
        "MDM1",
        "MDM2",
        "MDM3",
        "MDM4",
    }
    verification = review["evidence_verification"]
    assert verification["test_module"] == "tests/test_s0_modifier_denial_evidence.py"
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
    assert (report.required, report.covered) == (131, 0)
    assert {"RULESET_NOT_FROZEN", "MISSING_COVERAGE"} <= {issue.code for issue in report.issues}
