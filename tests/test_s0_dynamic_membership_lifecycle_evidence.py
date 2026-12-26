"""Independent conformance evidence for dynamic skill membership and lifetime.

The expectations come from ``bahamut-2018.3-16 sn=112`` footnote 1 and the
skill-effect classification section plus ``sn=118 O``: a skill acquired during
the current timing can still participate; a removed grant or dead actor gets
no new ordinary opportunity; source-attributed marks are cleaned while
independent rule effects retain their own lifetime; static continuous
capabilities require a live grant.
"""

from __future__ import annotations

import ast
import importlib
import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import InvocationRecord, RuleEffectRecord
from sgs.experiment import evaluate_admission, load_candidate_catalog, load_ledger
from sgs.rules.authoring import (
    DEATH_TIME,
    BoundPlayer,
    General,
    OncePerTurn,
    Skill,
)
from sgs.rules.domain import (
    RuleEffectEvent,
    RuleEffectUntil,
)
from sgs.rules.sdk import (
    ContentRegistry,
    ExtensionPackage,
    ModifierOp,
    ModifierSpec,
    RuleBook,
)
from tests.helpers import drive
from tests.test_standard_military_basic_rules import _runtime

ROOT = Path(__file__).resolve().parents[1]
S0 = ROOT / "rulesets" / "standard-military" / "s0"
MAP_PATH = S0 / "review-map.candidate.json"
P1, P2 = PlayerId(1), PlayerId(2)

TIMING = "test.s0-dynamic-membership/window"
BOOTSTRAP = SkillId("test.s0-dynamic-membership/bootstrap")
DOOMED = SkillId("test.s0-dynamic-membership/doomed")
LATE = SkillId("test.s0-dynamic-membership/late")
STATIC = SkillId("test.s0-dynamic-membership/static")
DEAD_PROBE = SkillId("test.s0-dynamic-membership/dead-probe")

_EVENTS: list[tuple[str, int]] = []


class _DynamicHost(General):
    id = "test.s0-dynamic-membership.host"
    name = "dynamic-host"
    faction = "test"
    max_health = 4

    bootstrap = Skill("同机召集", id=BOOTSTRAP)
    doomed = Skill("即将失去", id=DOOMED)
    late = Skill("同机获得", id=LATE)
    static = Skill("持续修正", id=STATIC)

    @bootstrap.trigger(TIMING, priority=100, limit=OncePerTurn())
    async def bootstrap_now(self: BoundPlayer, event: Any) -> None:
        del event
        await self.commit_skill()
        _EVENTS.append(("bootstrap", int(self.id)))
        if self.has_skill(DOOMED):
            await self.revoke_skill(DOOMED, message="测试：同机卡中撤销")
        if not self.has_skill(LATE):
            await self.grant_skill(LATE)

    @doomed.trigger(TIMING, priority=0, limit=OncePerTurn())
    async def doomed_now(self: BoundPlayer, event: Any) -> None:
        del event
        await self.commit_skill()
        _EVENTS.append(("doomed", int(self.id)))

    @late.trigger(TIMING, priority=0, limit=OncePerTurn())
    async def late_now(self: BoundPlayer, event: Any) -> None:
        del event
        await self.commit_skill()
        _EVENTS.append(("late", int(self.id)))

    @static.modifier()
    def static_draw() -> ModifierSpec:
        return ModifierSpec(
            "draw_count",
            0,
            0,
            ModifierOp.ADD,
            1,
            "测试：持有期间额定摸牌数 +1",
        )


class _DeadHost(General):
    id = "test.s0-dynamic-membership.dead-host"
    name = "dead-host"
    faction = "test"
    max_health = 4

    probe = Skill("死者探针", id=DEAD_PROBE)

    @probe.trigger(DEATH_TIME)
    async def death_time_probe(self: BoundPlayer, event: Any) -> None:
        del event
        _EVENTS.append(("death-time", int(self.id)))

    @probe.trigger(TIMING)
    async def ordinary_probe(self: BoundPlayer, event: Any) -> None:
        del event
        _EVENTS.append(("ordinary", int(self.id)))


def _book() -> RuleBook:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-dynamic-membership",
            version="1",
            generals=(_DynamicHost, _DeadHost),
        ),
        digest="5" * 64,
    )
    return RuleBook(registry.resolve())


def _statuses(recorder: Any, event_id: Any, skill: SkillId) -> tuple[str, ...]:
    return tuple(
        record.status
        for record in recorder.records
        if isinstance(record, InvocationRecord)
        and record.event_id == event_id
        and record.skill == skill
    )


@dataclass(frozen=True, slots=True)
class DynamicMembershipObservation:
    first_log: tuple[tuple[str, int], ...]
    bootstrap_statuses: tuple[str, ...]
    doomed_statuses: tuple[str, ...]
    late_statuses: tuple[str, ...]
    late_is_new_instance: bool
    late_counter_after_first: int
    second_log: tuple[tuple[str, int], ...]
    second_late_statuses: tuple[str, ...]
    static_before: int
    independent_before: int
    after_source_revoke: int
    after_independent_signal: int
    effect_records: tuple[tuple[str, int], ...]
    death_log_before_ordinary: tuple[tuple[str, int], ...]
    death_log_after_ordinary: tuple[tuple[str, int], ...]
    dead_ordinary_statuses: tuple[str, ...]
    invariants_ok: bool


def _violations(observation: DynamicMembershipObservation) -> set[str]:
    violations: set[str] = set()
    expected_commit = ("opportunity", "started", "committed", "completed")
    if observation.first_log != (("bootstrap", 1), ("late", 1)):
        violations.add("DM1")
    if observation.bootstrap_statuses != expected_commit:
        violations.add("DM1")
    if observation.doomed_statuses != ():
        violations.add("DM1")
    if observation.late_statuses != expected_commit:
        violations.add("DM1")
    if not observation.late_is_new_instance:
        violations.add("DM1")
    if observation.late_counter_after_first != 1:
        violations.add("DM1")
    if observation.second_log != ():
        violations.add("DM2")
    if observation.second_late_statuses != ():
        violations.add("DM2")
    # Base draw 2, held static +1, independent temporary +2; after revoking
    # the source grant only base 2 + independent +2 remains; its own signal
    # revokes the rest back to base 2.
    if observation.static_before != 3:
        violations.add("DM3")
    if observation.independent_before != 5:
        violations.add("DM3")
    if observation.after_source_revoke != 4:
        violations.add("DM3")
    if observation.after_independent_signal != 2:
        violations.add("DM3")
    if observation.effect_records != (("applied", 1), ("revoked", 1)):
        violations.add("DM3")
    if observation.death_log_before_ordinary != (("death-time", 2),):
        violations.add("DM4")
    if observation.death_log_after_ordinary != observation.death_log_before_ordinary:
        violations.add("DM4")
    if observation.dead_ordinary_statuses != ():
        violations.add("DM4")
    if not observation.invariants_ok:
        violations.add("DM5")
    return violations


def _observe() -> DynamicMembershipObservation:
    # Same-timing gain/revocation and turn-limit re-entry.
    runtime, rules, recorder, _ids = _runtime({}, seats=(1, 2), triggers=_book())
    bootstrap_instance = runtime.grant_skill(P1, BOOTSTRAP)
    doomed_instance = runtime.grant_skill(P1, DOOMED)
    _EVENTS.clear()
    first_event = drive(
        runtime,
        runtime.dispatch(TIMING, actor=P1, targets=(), summary="dynamic membership first"),
    )
    first_log = tuple(_EVENTS)
    bootstrap_statuses = _statuses(recorder, first_event.id, BOOTSTRAP)
    doomed_statuses = _statuses(recorder, first_event.id, DOOMED)
    late_statuses = _statuses(recorder, first_event.id, LATE)
    late_grants = [grant for grant in runtime.state.players[P1].skills if grant.skill == LATE]
    assert len(late_grants) == 1
    late_is_new_instance = late_grants[0].instance not in {
        bootstrap_instance,
        doomed_instance,
    }
    late_counter_after_first = runtime.counter(P1, late_grants[0].instance, "used_this_turn")
    _EVENTS.clear()
    second_event = drive(
        runtime,
        runtime.dispatch(TIMING, actor=P1, targets=(), summary="dynamic membership second"),
    )
    second_log = tuple(_EVENTS)
    second_late_statuses = _statuses(recorder, second_event.id, LATE)
    invariants_first = runtime.state.invariant_violations()

    # Static continuous capability versus an independent RuleEffect.
    runtime2, rules2, recorder2, _ids2 = _runtime({}, seats=(1, 2), triggers=_book())
    static_instance = runtime2.grant_skill(P2, STATIC)
    static_before = rules2.context.queries.draw_count(P2)
    effect = drive(
        runtime2,
        rules2.context.apply_rule_effect(
            source=f"skill:{STATIC}#instance:{static_instance}@invocation:1",
            subject=P2,
            modifier=ModifierSpec("draw_count", 0, 0, ModifierOp.ADD, 2, "测试：独立临时修正 +2"),
            until=RuleEffectUntil("probe.end", subject=P2),
        ),
    )
    independent_before = rules2.context.queries.draw_count(P2)
    runtime2.revoke_skill(P2, static_instance, reason="测试：撤销静态技能授予")
    after_source_revoke = rules2.context.queries.draw_count(P2)
    drive(
        runtime2,
        rules2.context.signal_rule_event(RuleEffectEvent("probe.end", subject=P2)),
    )
    after_independent_signal = rules2.context.queries.draw_count(P2)
    effect_records = tuple(
        (record.action, record.rule_effect_id)
        for record in recorder2.records
        if isinstance(record, RuleEffectRecord)
    )
    invariants_second = runtime2.state.invariant_violations()

    # Dead owner participates in death-time only, never a later ordinary event.
    runtime3, rules3, recorder3, _ids3 = _runtime({}, seats=(1, 2), triggers=_book())
    runtime3.set_phase_context(1, P1, "play")
    runtime3.grant_skill(P2, DEAD_PROBE)
    _EVENTS.clear()
    drive(runtime3, rules3.context.resolve_damage(P1, P2, 4))
    assert not runtime3.state.players[P2].alive
    death_log_before_ordinary = tuple(_EVENTS)
    before_second = len(recorder3.records)
    third_event = drive(
        runtime3,
        runtime3.dispatch(TIMING, actor=P1, targets=(), summary="dead owner ordinary probe"),
    )
    del third_event
    death_log_after_ordinary = tuple(_EVENTS)
    dead_ordinary_statuses = tuple(
        record.status
        for record in recorder3.records[before_second:]
        if isinstance(record, InvocationRecord)
        and record.skill == DEAD_PROBE
        and record.owner == P2
    )
    invariants_third = runtime3.state.invariant_violations()

    del runtime, rules, recorder
    del runtime2, rules2, recorder2, effect
    del runtime3, rules3, recorder3
    return DynamicMembershipObservation(
        first_log=first_log,
        bootstrap_statuses=bootstrap_statuses,
        doomed_statuses=doomed_statuses,
        late_statuses=late_statuses,
        late_is_new_instance=late_is_new_instance,
        late_counter_after_first=late_counter_after_first,
        second_log=second_log,
        second_late_statuses=second_late_statuses,
        static_before=static_before,
        independent_before=independent_before,
        after_source_revoke=after_source_revoke,
        after_independent_signal=after_independent_signal,
        effect_records=effect_records,
        death_log_before_ordinary=death_log_before_ordinary,
        death_log_after_ordinary=death_log_after_ordinary,
        dead_ordinary_statuses=dead_ordinary_statuses,
        invariants_ok=not (invariants_first or invariants_second or invariants_third),
    )


def test_dynamic_skill_membership_matches_source_lifecycle_oracle() -> None:
    observation = _observe()
    assert _violations(observation) == set()


def test_dynamic_membership_counterfactual_mutations_are_rejected_by_same_oracle() -> None:
    base = _observe()
    assert _violations(base) == set()
    mutations = (
        (replace(base, first_log=(("bootstrap", 1),)), {"DM1"}),
        (replace(base, doomed_statuses=("opportunity", "started")), {"DM1"}),
        (replace(base, late_statuses=("opportunity", "started")), {"DM1"}),
        (replace(base, late_is_new_instance=False), {"DM1"}),
        (replace(base, second_log=(("late", 1),)), {"DM2"}),
        (replace(base, after_source_revoke=5), {"DM3"}),
        (replace(base, after_source_revoke=2), {"DM3"}),
        (replace(base, after_independent_signal=3), {"DM3"}),
        (replace(base, death_log_after_ordinary=(("death-time", 2), ("ordinary", 2))), {"DM4"}),
        (replace(base, invariants_ok=False), {"DM5"}),
    )
    for mutated, expected in mutations:
        assert _violations(mutated) == expected


def test_dynamic_membership_evidence_is_linked_and_gate_stays_blocked() -> None:
    data = json.loads(MAP_PATH.read_text(encoding="utf-8"))
    review = next(
        item for item in data["reviews"] if item["id"] == "review.dynamic-membership-lifecycle"
    )
    assert review["obligation"] == "timing:dynamic-skill-membership"
    verification = review["evidence_verification"]
    assert verification["test_module"] == ("tests/test_s0_dynamic_membership_lifecycle_evidence.py")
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
