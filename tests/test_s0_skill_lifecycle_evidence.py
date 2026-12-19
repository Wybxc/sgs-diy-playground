"""Independent conformance evidence for same-turn grants and effect lifetimes."""

from __future__ import annotations

import ast
import importlib
import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from experiments.original_designs.wick_inheritor import EMBER, KINDLE
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import (
    EventRecord,
    InvocationRecord,
    RuleEffectRecord,
    StateRecord,
)
from sgs.experiment import evaluate_admission, load_candidate_catalog, load_ledger
from sgs.rules.domain import rule_effect_ledger
from sgs.rules.sdk import RuleBook
from sgs.rules.sdk.loader import ExtensionLoader
from sgs.rules.standard_military.actions import (
    UseActive,
    execute_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.loop import run_game
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _accept_first, _runtime

ROOT = Path(__file__).resolve().parents[1]
S0 = ROOT / "rulesets" / "standard-military" / "s0"
MAP_PATH = S0 / "review-map.candidate.json"
DESIGN = ROOT / "experiments" / "original_designs" / "wick_inheritor.py"
P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)


def _select_first_list(
    observation: Observation, request: DecisionRequest, choice: ChoiceView
) -> Selection:
    if choice.kind == "subset":
        return Selection("list", items=(pick(choice.options[0].handle),))
    return _accept_first(observation, request, choice)


def _active_action(rules: Any, player: PlayerId, skill: Any) -> UseActive:
    [action] = [
        item
        for item in generate_play_actions(rules, player).iter_actions()
        if isinstance(item, UseActive) and item.skill == skill
    ]
    return action


@dataclass(frozen=True, slots=True)
class PhaseLifecycleObservation:
    source_grant_gone: bool
    effect_active_after_source_revoke: bool
    effect_applied_seq: int
    source_revoke_seq: int
    grant_seq: int
    phase_end_seq: int
    granted_opportunity_seq: int
    granted_revoke_seq: int
    effect_revoked_seq: int
    applied_effect_id: int
    revoked_effect_id: int


def _phase_lifecycle_violations(observation: PhaseLifecycleObservation) -> set[str]:
    """Check distilled same-timing membership and independent-lifetime constraints."""

    violations: set[str] = set()
    if not (
        observation.grant_seq < observation.granted_opportunity_seq < observation.granted_revoke_seq
    ):
        violations.add("L1")
    if (
        observation.applied_effect_id != observation.revoked_effect_id
        or not observation.source_grant_gone
        or not observation.effect_active_after_source_revoke
        or not (
            observation.effect_applied_seq
            < observation.source_revoke_seq
            < observation.effect_revoked_seq
        )
    ):
        violations.add("L2")
    if not (
        observation.source_revoke_seq
        < observation.phase_end_seq
        < observation.granted_opportunity_seq
        < observation.granted_revoke_seq
        < observation.effect_revoked_seq
    ):
        violations.add("L3")
    return violations


def _grant_isolation_violations(
    *,
    revoked_instance: int,
    observed_opportunity_instances: tuple[int, ...],
    remaining_instances: tuple[int, ...],
) -> set[str]:
    violations: set[str] = set()
    if revoked_instance in observed_opportunity_instances:
        violations.add("L4")
    if observed_opportunity_instances != (2,):
        violations.add("L4")
    if remaining_instances:
        violations.add("L4")
    return violations


def _first_seq(records: tuple[Any, ...] | list[Any], predicate: Any, *, label: str) -> int:
    matches = [record.seq for record in records if predicate(record)]
    assert len(matches) == 1, label
    return int(matches[0])


def test_phase_scoped_grant_and_independent_effect_match_source_constraints() -> None:
    content = ExtensionLoader().load_paths([DESIGN])
    runtime, rules, recorder, _ids = _runtime(
        {1: (), 2: (), 3: ()},
        seats=(1, 2, 3),
        policies={P1: ScriptedPolicy(_select_first_list)},
        triggers=RuleBook(content),
    )
    state = runtime.state
    runtime.grant_skill(P1, KINDLE)
    enter_play(runtime, 1, 1)

    drive(runtime, execute_play_action(rules, P1, _active_action(rules, P1, KINDLE)))

    source_grant_gone = state.players[P1].skills == []
    [grant] = state.players[P2].skills
    assert (grant.instance, grant.skill) == (2, EMBER)
    [active_effect] = rule_effect_ledger(runtime).active
    effect_active_after_source_revoke = rule_effect_ledger(runtime).is_active(active_effect)
    assert not [
        action
        for action in generate_play_actions(rules, P1).iter_actions()
        if isinstance(action, UseActive) and action.skill == KINDLE
    ]

    loop = drive(runtime, run_game(runtime, max_phases=1, max_actions=1))
    assert loop.stop_reason == "max_phases"
    records = recorder.records
    observation = PhaseLifecycleObservation(
        source_grant_gone=source_grant_gone,
        effect_active_after_source_revoke=effect_active_after_source_revoke,
        effect_applied_seq=_first_seq(
            records,
            lambda record: (
                isinstance(record, RuleEffectRecord)
                and record.action == "applied"
                and record.rule_effect_id == active_effect.id
            ),
            label="applied effect",
        ),
        source_revoke_seq=_first_seq(
            records,
            lambda record: (
                isinstance(record, StateRecord) and record.reason == "薪传：传火完成后失去本技能"
            ),
            label="source grant revoke",
        ),
        grant_seq=_first_seq(
            records,
            lambda record: (
                isinstance(record, StateRecord) and record.reason == f"grant skill {EMBER}"
            ),
            label="ember grant",
        ),
        phase_end_seq=_first_seq(
            records,
            lambda record: isinstance(record, EventRecord) and record.timing == "phase.end",
            label="phase end event",
        ),
        granted_opportunity_seq=_first_seq(
            records,
            lambda record: (
                isinstance(record, InvocationRecord)
                and record.skill == EMBER
                and record.status == "opportunity"
            ),
            label="ember opportunity",
        ),
        granted_revoke_seq=_first_seq(
            records,
            lambda record: (
                isinstance(record, StateRecord) and record.reason == "余烬：阶段末临时授予结束"
            ),
            label="ember self revoke",
        ),
        effect_revoked_seq=_first_seq(
            records,
            lambda record: (
                isinstance(record, RuleEffectRecord)
                and record.action == "revoked"
                and record.rule_effect_id == active_effect.id
            ),
            label="effect revoke",
        ),
        applied_effect_id=int(active_effect.id),
        revoked_effect_id=int(
            next(
                record.rule_effect_id
                for record in records
                if isinstance(record, RuleEffectRecord)
                and record.action == "revoked"
                and record.rule_effect_id == active_effect.id
            )
        ),
    )
    assert _phase_lifecycle_violations(observation) == set()
    stages = [
        record.status
        for record in records
        if isinstance(record, InvocationRecord) and record.skill == EMBER
    ]
    assert stages == ["opportunity", "started", "completed"]
    assert state.players[P2].skills == []
    assert len(state.hand(P2)) == 1
    assert rule_effect_ledger(runtime).active == ()
    assert state.invariant_violations() == []


def test_phase_lifecycle_counterfactual_mutations_are_rejected_by_same_oracle() -> None:
    correct = PhaseLifecycleObservation(
        source_grant_gone=True,
        effect_active_after_source_revoke=True,
        effect_applied_seq=5,
        source_revoke_seq=12,
        grant_seq=8,
        phase_end_seq=15,
        granted_opportunity_seq=17,
        granted_revoke_seq=21,
        effect_revoked_seq=23,
        applied_effect_id=1,
        revoked_effect_id=1,
    )
    assert _phase_lifecycle_violations(correct) == set()

    snapshot_membership = replace(correct, granted_opportunity_seq=-1)
    assert "L1" in _phase_lifecycle_violations(snapshot_membership)

    cancel_on_source_loss = replace(
        correct,
        effect_active_after_source_revoke=False,
        effect_revoked_seq=12,
    )
    assert "L2" in _phase_lifecycle_violations(cancel_on_source_loss)

    revoke_before_phase_end = replace(correct, phase_end_seq=25)
    assert "L3" in _phase_lifecycle_violations(revoke_before_phase_end)

    assert "L4" in _grant_isolation_violations(
        revoked_instance=2,
        observed_opportunity_instances=(2,),
        remaining_instances=(),
    )
    assert "L4" in _grant_isolation_violations(
        revoked_instance=2,
        observed_opportunity_instances=(3,),
        remaining_instances=(3,),
    )


def test_revoking_one_grant_instance_does_not_suppress_another() -> None:
    content = ExtensionLoader().load_paths([DESIGN])
    runtime, _rules, recorder, _ids = _runtime(
        {1: (), 2: (), 3: ()},
        seats=(1, 2, 3),
        triggers=RuleBook(content),
    )
    state = runtime.state
    instance_one = runtime.grant_skill(P2, EMBER)
    instance_two = runtime.grant_skill(P2, EMBER)
    assert (instance_one, instance_two) == (1, 2)
    runtime.revoke_skill(P2, instance_one, reason="证据：撤销一个同名授予实例")
    assert [(grant.instance, grant.skill) for grant in state.players[P2].skills] == [
        (instance_two, EMBER)
    ]

    drive(runtime, runtime.dispatch("phase.end", actor=P1, targets=(P1,), summary="证据窗口"))
    opportunities = tuple(
        int(record.instance or 0)
        for record in recorder.records
        if isinstance(record, InvocationRecord)
        and record.skill == EMBER
        and record.status == "opportunity"
    )
    remaining = tuple(grant.instance for grant in state.players[P2].skills)
    assert (
        _grant_isolation_violations(
            revoked_instance=instance_one,
            observed_opportunity_instances=opportunities,
            remaining_instances=remaining,
        )
        == set()
    )
    assert len(state.hand(P2)) == 1

    drive(runtime, runtime.dispatch("phase.end", actor=P1, targets=(P1,), summary="证据窗口二"))
    opportunities_after = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord)
        and record.skill == EMBER
        and record.status == "opportunity"
        and record.instance == instance_two
    ]
    assert len(opportunities_after) == 1


def _test_nodes() -> set[str]:
    nodes: set[str] = set()
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                nodes.add(f"tests/{path.name}::{node.name}")
    return nodes


def test_dynamic_grant_evidence_is_linked_and_admission_stays_blocked() -> None:
    data = json.loads(MAP_PATH.read_text(encoding="utf-8"))
    review = next(
        item for item in data["reviews"] if item["id"] == "review.dynamic-grant-phase-lifecycle"
    )
    assert review["obligation"] == "timing:dynamic-skill-membership"
    assert review["source_locator"].startswith(f"{data['baseline']} sn=112")
    verification = review["evidence_verification"]
    assert verification["test_module"] == "tests/test_s0_skill_lifecycle_evidence.py"
    assert {item["id"] for item in review["independent_expectations"]} == {
        "L1",
        "L2",
        "L3",
        "L4",
    }
    assert {item["id"] for item in review["counterfactual_mutations"]} == {
        "LM1",
        "LM2",
        "LM3",
        "LM4",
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
    assert {issue.code for issue in report.issues} >= {"RULESET_NOT_FROZEN", "MISSING_COVERAGE"}
    assert verification["admission"] == {
        "status": "blocked",
        "formal_covered": False,
        "reason": (
            "ruleset remains candidate-not-locked; candidate obligation evidence does not "
            "change the 130-required/0-covered admission report"
        ),
    }
