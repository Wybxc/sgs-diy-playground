"""Independent conformance evidence for response permission conflict composition."""

from __future__ import annotations

import ast
import importlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import DecisionRecord
from sgs.engine.state import SkillGrant
from sgs.experiment import evaluate_admission, load_candidate_catalog, load_ledger
from sgs.rules.authoring import (
    BoundPlayer,
    General,
    ResponsePurpose,
    ResponseQuery,
    ResponseRuleModifier,
    ResponseRuleOp,
    Skill,
)
from sgs.rules.domain import (
    CardOperation,
    PublicActorState,
    ResponseContribution,
    evaluate_response_rules,
)
from sgs.rules.domain import ResponseRuleOp as DomainResponseRuleOp
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.actions import (
    UseActive,
    execute_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.basic import EVADE
from sgs.rules.standard_military.tricks import ARCHERY, TrickCardRules
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime

ROOT = Path(__file__).resolve().parents[1]
S0 = ROOT / "rulesets" / "standard-military" / "s0"
MAP_PATH = S0 / "review-map.candidate.json"
P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
PERMIT_SKILL = SkillId("test.s0-evidence.response-permit")
FORBID_SKILL = SkillId("test.s0-evidence.response-forbid")


@dataclass(frozen=True, slots=True)
class ExpectedContribution:
    source: str
    op: DomainResponseRuleOp
    layer: int
    priority: int
    seat: int
    instance: int

    @property
    def order_key(self) -> tuple[int, int, int, int, str]:
        return (self.layer, self.priority, self.seat, self.instance, self.source)


def _rule_eval_violations(
    specs: tuple[ExpectedContribution, ...],
    *,
    observed_order: tuple[str, ...],
    observed_allowed: bool,
    base_allowed: bool = True,
) -> set[str]:
    """Check only the distilled sn=112 denial-over-affirmation constraints."""

    violations: set[str] = set()
    expected_order = tuple(spec.source for spec in sorted(specs, key=lambda item: item.order_key))
    if observed_order != expected_order:
        violations.add("R1")
    has_forbid = any(spec.op is DomainResponseRuleOp.FORBID for spec in specs)
    has_permit = any(spec.op is DomainResponseRuleOp.PERMIT for spec in specs)
    expected_allowed = False if has_forbid else has_permit or base_allowed
    if observed_allowed != expected_allowed:
        violations.add("R2")
    return violations


def _eligibility_path_violations(
    *,
    denied_decisions: int,
    allowed_other_decisions: int,
    state_unchanged: bool,
    records_unchanged: bool,
    denied_took_damage: bool,
    allowed_other_kept_health: bool,
) -> set[str]:
    violations: set[str] = set()
    if denied_decisions or not allowed_other_decisions or not denied_took_damage:
        violations.add("R3")
    if not allowed_other_kept_health or not state_unchanged or not records_unchanged:
        violations.add("R3")
    return violations


def _mutate_later_affirmation_wins(
    specs: tuple[ExpectedContribution, ...], *, base_allowed: bool = True
) -> bool:
    allowed = base_allowed
    for spec in sorted(specs, key=lambda item: item.order_key):
        allowed = spec.op is DomainResponseRuleOp.PERMIT
    return allowed


def test_production_response_evaluation_matches_independent_conflict_oracle() -> None:
    specs = (
        ExpectedContribution("static.permit", DomainResponseRuleOp.PERMIT, 100, 0, 1, 2),
        ExpectedContribution("temporary.forbid", DomainResponseRuleOp.FORBID, 10, 0, 1, 1),
    )
    production_contributions = tuple(
        ResponseContribution(
            source=spec.source,
            op=ResponseRuleOp(spec.op.value),
            layer=spec.layer,
            priority=spec.priority,
            seat=spec.seat,
            instance=spec.instance,
        )
        for spec in specs
    )

    result = evaluate_response_rules(production_contributions)

    observed_order = tuple(item.source for item in result.contributions)
    assert observed_order == ("temporary.forbid", "static.permit")
    assert not result.allowed
    assert (
        _rule_eval_violations(
            specs,
            observed_order=observed_order,
            observed_allowed=result.allowed,
        )
        == set()
    )


def test_counterfactual_conflict_mutations_are_rejected_by_the_same_oracle() -> None:
    specs = (
        ExpectedContribution("static.permit", DomainResponseRuleOp.PERMIT, 100, 0, 1, 2),
        ExpectedContribution("temporary.forbid", DomainResponseRuleOp.FORBID, 10, 0, 1, 1),
    )
    canonical = ("temporary.forbid", "static.permit")
    assert _rule_eval_violations(specs, observed_order=canonical, observed_allowed=False) == set()

    later_wins = _mutate_later_affirmation_wins(specs)
    assert later_wins is True
    assert "R2" in _rule_eval_violations(
        specs,
        observed_order=canonical,
        observed_allowed=later_wins,
    )
    input_order = tuple(spec.source for spec in specs)
    assert input_order != canonical
    assert "R1" in _rule_eval_violations(
        specs,
        observed_order=input_order,
        observed_allowed=False,
    )
    assert "R3" in _eligibility_path_violations(
        denied_decisions=1,
        allowed_other_decisions=1,
        state_unchanged=True,
        records_unchanged=True,
        denied_took_damage=True,
        allowed_other_kept_health=True,
    )
    assert "R3" in _eligibility_path_violations(
        denied_decisions=0,
        allowed_other_decisions=1,
        state_unchanged=False,
        records_unchanged=True,
        denied_took_damage=True,
        allowed_other_kept_health=True,
    )


class _PermitGeneral(General):
    id = "test.s0-evidence.permit-general"
    name = "evidence-permit-general"
    faction = "test"
    max_health = 4

    permit = Skill("高优先级许可", id=PERMIT_SKILL)

    @permit.response_rule(
        layer=100,
        priority=0,
        effect=ResponseRuleOp.PERMIT,
        reason="证据：高优先级肯定响应许可",
    )
    def permit_p2(self: BoundPlayer, query: ResponseQuery) -> bool:
        return query.purpose is ResponsePurpose.EVADE and query.responder.id == P2


class _TemporaryForbidGeneral(General):
    id = "test.s0-evidence.forbid-general"
    name = "evidence-forbid-general"
    faction = "test"
    max_health = 4

    forbid = Skill("低优先级临时禁止", id=FORBID_SKILL)

    @forbid.active(offer="证据：建立临时禁止", when=lambda self: self.is_play_phase())
    async def forbid_p2(self: BoundPlayer) -> None:
        await self.apply_rule_effect(
            ResponseRuleModifier(
                op=ResponseRuleOp.FORBID,
                when=lambda query: (
                    query.purpose is ResponsePurpose.EVADE
                    and query.source is not None
                    and query.source.id == P1
                    and query.responder.id == P2
                ),
                layer=10,
                priority=0,
                reason="证据：低优先级临时否定",
            )
        )


def _book() -> RuleBook:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-response-conflict-evidence",
            version="1",
            generals=(_PermitGeneral, _TemporaryForbidGeneral),
        ),
        digest="a" * 64,
    )
    return RuleBook(registry.resolve())


def _active_action(rules: Any, player: PlayerId, skill: SkillId) -> UseActive:
    [action] = [
        item
        for item in generate_play_actions(rules, player).iter_actions()
        if isinstance(item, UseActive) and item.skill == skill
    ]
    return action


def test_denial_skips_only_blocked_responder_through_real_production_path() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (ARCHERY,), 2: (EVADE,), 3: (EVADE,)},
        seats=(1, 2, 3),
        triggers=_book(),
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, PERMIT_SKILL))
    state.players[P1].skills.append(SkillGrant(2, FORBID_SKILL))
    archery = ids[1][0]
    p2_evade = ids[2][0]
    enter_play(runtime, 1, 1)
    drive(
        runtime,
        execute_play_action(rules, P1, _active_action(rules, P1, FORBID_SKILL)),
    )

    query = ResponseQuery(
        responder=PublicActorState(
            P2, state.players[P2].health, state.players[P2].max_health, True
        ),
        source=PublicActorState(P1, state.players[P1].health, state.players[P1].max_health, True),
        target=PublicActorState(P2, state.players[P2].health, state.players[P2].max_health, True),
        purpose=ResponsePurpose.EVADE,
        operation=CardOperation.PLAY,
        names=frozenset({EVADE}),
    )
    before_state = state.snapshot()
    before_records = len(recorder.records)
    eligibility = rules.context.queries.can_respond(query)
    state_unchanged = state.snapshot() == before_state
    records_unchanged = len(recorder.records) == before_records
    observed_order = tuple(item.source for item in eligibility.contributions)
    assert [item.op for item in eligibility.contributions] == [
        ResponseRuleOp.FORBID,
        ResponseRuleOp.PERMIT,
    ]
    assert not eligibility.allowed
    assert (
        _rule_eval_violations(
            (
                ExpectedContribution(
                    eligibility.contributions[0].source,
                    DomainResponseRuleOp.FORBID,
                    10,
                    0,
                    1,
                    2,
                ),
                ExpectedContribution(
                    eligibility.contributions[1].source,
                    DomainResponseRuleOp.PERMIT,
                    100,
                    0,
                    1,
                    1,
                ),
            ),
            observed_order=observed_order,
            observed_allowed=eligibility.allowed,
        )
        == set()
    )

    trick_rules = TrickCardRules(runtime)
    drive(runtime, trick_rules.use_archery(P1, archery))

    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    p2_decisions = [
        record
        for record in decisions
        if record.player == P2 and record.context == "standard_military.tricks/archery_evade"
    ]
    p3_decisions = [
        record
        for record in decisions
        if record.player == P3 and record.context == "standard_military.tricks/archery_evade"
    ]
    assert len(p3_decisions) == 1 and p3_decisions[0].accepted
    assert (
        _eligibility_path_violations(
            denied_decisions=len(p2_decisions),
            allowed_other_decisions=len(p3_decisions),
            state_unchanged=state_unchanged,
            records_unchanged=records_unchanged,
            denied_took_damage=state.players[P2].health == 3,
            allowed_other_kept_health=state.players[P3].health == 4,
        )
        == set()
    )
    assert state.hand(P2) == (p2_evade,)
    assert state.hand(P3) == ()
    assert state.invariant_violations() == []


def _test_nodes() -> set[str]:
    nodes: set[str] = set()
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                nodes.add(f"tests/{path.name}::{node.name}")
    return nodes


def test_response_conflict_evidence_is_linked_and_admission_stays_blocked() -> None:
    data = json.loads(MAP_PATH.read_text(encoding="utf-8"))
    review = next(
        item for item in data["reviews"] if item["id"] == "review.response-permission-conflict"
    )
    assert review["obligation"] == "modifier:composition-and-conflict"
    assert review["source_locator"].startswith(f"{data['baseline']} sn=112 一.1")
    verification = review["evidence_verification"]
    assert verification["test_module"] == "tests/test_s0_response_conflict_evidence.py"
    assert {item["id"] for item in review["independent_expectations"]} == {"R1", "R2", "R3"}
    assert {item["id"] for item in review["counterfactual_mutations"]} == {
        "RM1",
        "RM2",
        "RM3",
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
