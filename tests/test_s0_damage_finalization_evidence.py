"""Independent conformance evidence for production damage finalization and chain floor."""

from __future__ import annotations

import ast
import importlib
import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from sgs.contracts.ids import CardEffectId, PlayerId, SkillId
from sgs.engine.events import GameEvent, TriggerHandler, TriggerInvocation
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.experiment import evaluate_admission, load_candidate_catalog, load_ledger
from sgs.rules.domain import (
    CapabilityCategory,
    DamageEditor,
    DamageNature,
    DisableCapabilities,
    RuleEffectUntil,
)
from sgs.rules.domain.damage import typed_window
from sgs.rules.standard_military.play import (
    CHAIN_KEY,
    CHAIN_NAMESPACE,
    is_chained,
)
from tests.helpers import drive
from tests.test_rule_chain_semantics import (
    P1,
    P2,
    P3,
    ChainProbe,
)
from tests.test_rule_chain_semantics import _runtime as _chain_runtime
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime

ROOT = Path(__file__).resolve().parents[1]
S0 = ROOT / "rulesets" / "standard-military" / "s0"
MAP_PATH = S0 / "review-map.candidate.json"
DECK = ZoneRef(ZoneKind.DECK)


class _DamageBeforeProbe:
    """Capture one typed damage.before window and optionally edit or prevent it."""

    def __init__(self, target: PlayerId, mode: str) -> None:
        self.target = target
        self.mode = mode
        self.before_amounts: list[int] = []
        self.after_amounts: list[int] = []
        self.handler_calls = 0

        async def handler(
            runtime: GameRuntime,
            event: GameEvent,
            player: PlayerId,
            instance: int | None,
        ) -> None:
            del runtime, player, instance
            window = typed_window(event)
            assert isinstance(window, DamageEditor)
            self.handler_calls += 1
            self.before_amounts.append(window.proposal.amount)
            if self.mode == "increment":
                window.set_amount(window.proposal.amount + 1)
            elif self.mode == "prevent":
                window.prevent("s0-evidence synthetic prevention")
            else:
                raise AssertionError(f"unknown before mode {self.mode!r}")
            self.after_amounts.append(window.proposal.amount)

        self.handler: TriggerHandler = handler
        self.skill = SkillId(f"test.s0-damage-evidence/{mode}")

    def collect(
        self, timing: str, event: GameEvent, state: GameState
    ) -> tuple[TriggerInvocation, ...]:
        del state
        if timing != "damage.before" or event.targets != (self.target,):
            return ()
        return (
            TriggerInvocation(
                skill=self.skill,
                player=P1,
                instance=None,
                order=(0, 0, 0),
                handler=self.handler,
                declaration_id=str(self.skill),
            ),
        )


def _equip_armor(state: GameState, player: PlayerId, name: str) -> None:
    card = next(item for item in state.cards_in(DECK) if state.cards[item].name == name)
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))


@dataclass(frozen=True, slots=True)
class BeforeOrderObservation:
    before_amounts: tuple[int, ...]
    proposed_after_before: tuple[int, ...]
    dealt: int
    hp_before: int
    hp_after: int
    probe_calls: int


def _before_order_violations(observation: BeforeOrderObservation) -> set[str]:
    """Check sn=118 H armor ordering after an editable damage.before window."""

    violations: set[str] = set()
    if observation.probe_calls != 1:
        violations.add("F1")
    if observation.before_amounts != (2,):
        violations.add("F1")
    if observation.proposed_after_before != (3,):
        violations.add("F1")
    if observation.dealt != 1:
        violations.add("F1")
    if observation.hp_after != observation.hp_before - observation.dealt:
        violations.add("F1")
    return violations


@dataclass(frozen=True, slots=True)
class PreventionObservation:
    proposed_amount: int
    prevented: bool
    finalized_signal_seen: bool
    dealt: int
    hp_unchanged: bool
    primary_still_chained: bool
    other_still_chained: bool
    follow_up_count: int
    probe_calls: int


def _prevention_violations(observation: PreventionObservation) -> set[str]:
    """Check sn=118 H/J prevention precedes finalization, armor and chain work."""

    violations: set[str] = set()
    if observation.probe_calls != 1 or observation.proposed_amount != 1:
        violations.add("F2")
    if not observation.prevented or observation.dealt != 0 or not observation.hp_unchanged:
        violations.add("F2")
    if observation.finalized_signal_seen:
        violations.add("F2")
    if (
        not observation.primary_still_chained
        or not observation.other_still_chained
        or observation.follow_up_count != 0
    ):
        violations.add("F2")
    return violations


@dataclass(frozen=True, slots=True)
class FinalizedDisableObservation:
    before_amounts: tuple[int, ...]
    proposed_after_before: tuple[int, ...]
    dealt: int
    finalized_signal_seen: bool
    armor_effect_active_after: bool
    hp_after: int
    probe_calls: int


def _finalized_disable_violations(observation: FinalizedDisableObservation) -> set[str]:
    """Check sn=123 armor-disable lifetime through damage.finalized."""

    violations: set[str] = set()
    if observation.probe_calls != 1:
        violations.add("F3")
    if observation.before_amounts != (1,) or observation.proposed_after_before != (2,):
        violations.add("F3")
    if observation.dealt != 2 or observation.hp_after != 2:
        violations.add("F3")
    if not observation.finalized_signal_seen or observation.armor_effect_active_after:
        violations.add("F3")
    return violations


@dataclass(frozen=True, slots=True)
class ChainFloorObservation:
    primary_dealt: int
    hp_before: int
    hp_reduced: int
    hp_after_application: int
    follow_up_amounts: tuple[int, ...]
    follow_up_hp_reduced: tuple[int, ...]
    primary_reset_before_deduction: bool
    all_chain_marks_cleared: bool
    follow_up_count: int


def _chain_floor_violations(observation: ChainFloorObservation) -> set[str]:
    """Check sn=118 J / sn=120 footnote 31 actual HP reduction in chain propagation."""

    violations: set[str] = set()
    expected_reduced = min(max(observation.hp_before, 0), observation.primary_dealt)
    if observation.hp_reduced != expected_reduced:
        violations.add("F4")
    if observation.hp_after_application != observation.hp_before - observation.hp_reduced:
        violations.add("F4")
    if observation.hp_before < observation.primary_dealt and observation.hp_after_application != 0:
        violations.add("F4")
    if (
        any(amount != observation.hp_reduced for amount in observation.follow_up_amounts)
        or any(amount != observation.hp_reduced for amount in observation.follow_up_hp_reduced)
        or not observation.primary_reset_before_deduction
        or not observation.all_chain_marks_cleared
        or observation.follow_up_count > 1
    ):
        violations.add("F5")
    return violations


def _observe_silver_lion_before_order() -> BeforeOrderObservation:
    probe = _DamageBeforeProbe(P2, "increment")
    runtime, rules, _recorder, _ids = _basic_runtime(
        {},
        seats=(1, 2),
        triggers=probe,
    )
    state = runtime.state
    _equip_armor(state, P2, "白银狮子")
    runtime.set_phase_context(1, P1, "play")

    outcome = drive(runtime, rules.context.resolve_damage(P1, P2, 2))

    assert state.invariant_violations() == []
    return BeforeOrderObservation(
        before_amounts=tuple(probe.before_amounts),
        proposed_after_before=tuple(probe.after_amounts),
        dealt=outcome.dealt,
        hp_before=4,
        hp_after=state.players[P2].health,
        probe_calls=probe.handler_calls,
    )


def _observe_prevented_chain_damage() -> PreventionObservation:
    probe = _DamageBeforeProbe(P2, "prevent")
    runtime, rules, _recorder, _ids = _basic_runtime(
        {},
        seats=(1, 2, 3),
        triggers=probe,
    )
    state = runtime.state
    _equip_armor(state, P2, "藤甲")
    runtime.set_mark(P2, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    runtime.set_mark(P3, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    runtime.set_phase_context(1, P1, "play")
    effect_id = CardEffectId(901)
    marker = drive(
        runtime,
        rules.context.apply_rule_effect(
            source="test.s0-damage-evidence/finalized-probe",
            subject=P2,
            modifier=DisableCapabilities(CapabilityCategory.MOUNT),
            correlation_effect=effect_id,
            until=RuleEffectUntil("damage.finalized", subject=P2, card_effect=effect_id),
        ),
    )
    before_health = state.players[P2].health

    outcome = drive(
        runtime,
        rules.context.resolve_damage(
            P1,
            P2,
            1,
            nature=DamageNature.FIRE,
            source_effect=effect_id,
        ),
    )

    assert state.invariant_violations() == []
    assert probe.before_amounts == [1] and probe.after_amounts == [1]
    return PreventionObservation(
        proposed_amount=probe.after_amounts[-1],
        prevented=outcome.prevented,
        finalized_signal_seen=marker not in rules.context.rule_effects.active,
        dealt=outcome.dealt,
        hp_unchanged=state.players[P2].health == before_health,
        primary_still_chained=is_chained(state, P2),
        other_still_chained=is_chained(state, P3),
        follow_up_count=len(outcome.follow_up),
        probe_calls=probe.handler_calls,
    )


def _observe_armor_disabled_until_finalized() -> FinalizedDisableObservation:
    probe = _DamageBeforeProbe(P2, "increment")
    runtime, rules, _recorder, _ids = _basic_runtime(
        {},
        seats=(1, 2),
        triggers=probe,
    )
    state = runtime.state
    _equip_armor(state, P2, "白银狮子")
    runtime.set_phase_context(1, P1, "play")
    effect_id = CardEffectId(902)
    marker = drive(
        runtime,
        rules.context.apply_rule_effect(
            source="test.s0-damage-evidence/qinggang-probe",
            subject=P2,
            modifier=DisableCapabilities(CapabilityCategory.ARMOR),
            correlation_effect=effect_id,
            until=RuleEffectUntil("damage.finalized", subject=P2, card_effect=effect_id),
        ),
    )

    outcome = drive(
        runtime,
        rules.context.resolve_damage(P1, P2, 1, source_effect=effect_id),
    )

    assert state.invariant_violations() == []
    return FinalizedDisableObservation(
        before_amounts=tuple(probe.before_amounts),
        proposed_after_before=tuple(probe.after_amounts),
        dealt=outcome.dealt,
        finalized_signal_seen=marker not in rules.context.rule_effects.active,
        armor_effect_active_after=marker in rules.context.rule_effects.active,
        hp_after=state.players[P2].health,
        probe_calls=probe.handler_calls,
    )


def _observe_health_floor_and_chain_amount() -> ChainFloorObservation:
    probe = ChainProbe()
    runtime, rules, _recorder, _cards = _chain_runtime(
        seats=(P1, P2, P3),
        probe=probe,
    )
    state = runtime.state
    runtime.set_phase_context(1, P1, "play")
    runtime.set_mark(P2, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    runtime.set_mark(P3, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    state.players[P2].health = 1

    outcome = drive(
        runtime,
        rules.context.resolve_damage(
            P1,
            P2,
            3,
            nature=DamageNature.FIRE,
        ),
    )

    assert state.invariant_violations() == []
    before_p2 = next(
        marks
        for timing, targets, marks in probe.observed
        if timing == "damage.before" and targets == (P2,)
    )
    dying_p2 = next(
        marks
        for timing, targets, marks in probe.observed
        if timing == "dying.enter" and targets == (P2,)
    )
    return ChainFloorObservation(
        primary_dealt=outcome.dealt,
        hp_before=1,
        hp_reduced=outcome.hp_reduced,
        hp_after_application=outcome.hp_after_application,
        follow_up_amounts=tuple(item.dealt for item in outcome.follow_up),
        follow_up_hp_reduced=tuple(item.hp_reduced for item in outcome.follow_up),
        primary_reset_before_deduction=(
            before_p2[(P2, CHAIN_NAMESPACE, CHAIN_KEY)] == 1
            and dying_p2.get((P2, CHAIN_NAMESPACE, CHAIN_KEY), 0) == 0
        ),
        all_chain_marks_cleared=(
            runtime.mark(P2, CHAIN_NAMESPACE, CHAIN_KEY) == 0
            and runtime.mark(P3, CHAIN_NAMESPACE, CHAIN_KEY) == 0
        ),
        follow_up_count=len(outcome.follow_up),
    )


def test_production_damage_finalization_matches_independent_source_constraints() -> None:
    before_order = _observe_silver_lion_before_order()
    prevention = _observe_prevented_chain_damage()
    finalized_disable = _observe_armor_disabled_until_finalized()
    chain_floor = _observe_health_floor_and_chain_amount()

    assert before_order.before_amounts == (2,)
    assert before_order.proposed_after_before == (3,)
    assert before_order.dealt == 1 and before_order.hp_after == 3
    assert prevention.prevented and prevention.follow_up_count == 0
    assert prevention.primary_still_chained and prevention.other_still_chained
    assert finalized_disable.dealt == 2 and finalized_disable.finalized_signal_seen
    assert not finalized_disable.armor_effect_active_after
    assert (
        chain_floor.primary_dealt,
        chain_floor.hp_before,
        chain_floor.hp_reduced,
        chain_floor.hp_after_application,
    ) == (3, 1, 1, 0)
    assert chain_floor.follow_up_amounts == (1,)
    assert chain_floor.follow_up_hp_reduced == (1,)
    assert chain_floor.follow_up_count == 1
    assert chain_floor.primary_reset_before_deduction and chain_floor.all_chain_marks_cleared

    assert _before_order_violations(before_order) == set()
    assert _prevention_violations(prevention) == set()
    assert _finalized_disable_violations(finalized_disable) == set()
    assert _chain_floor_violations(chain_floor) == set()


def test_counterfactual_damage_finalization_mutations_are_rejected_by_same_oracles() -> None:
    before_order = BeforeOrderObservation(
        before_amounts=(2,),
        proposed_after_before=(3,),
        dealt=1,
        hp_before=4,
        hp_after=3,
        probe_calls=1,
    )
    assert _before_order_violations(before_order) == set()
    assert "F1" in _before_order_violations(replace(before_order, before_amounts=(1,)))
    assert "F1" in _before_order_violations(replace(before_order, dealt=2))
    assert "F1" in _before_order_violations(replace(before_order, hp_after=4))

    prevention = PreventionObservation(
        proposed_amount=1,
        prevented=True,
        finalized_signal_seen=False,
        dealt=0,
        hp_unchanged=True,
        primary_still_chained=True,
        other_still_chained=True,
        follow_up_count=0,
        probe_calls=1,
    )
    assert _prevention_violations(prevention) == set()
    assert "F2" in _prevention_violations(replace(prevention, finalized_signal_seen=True))
    assert "F2" in _prevention_violations(replace(prevention, primary_still_chained=False))
    assert "F2" in _prevention_violations(replace(prevention, follow_up_count=1))

    finalized_disable = FinalizedDisableObservation(
        before_amounts=(1,),
        proposed_after_before=(2,),
        dealt=2,
        finalized_signal_seen=True,
        armor_effect_active_after=False,
        hp_after=2,
        probe_calls=1,
    )
    assert _finalized_disable_violations(finalized_disable) == set()
    assert "F3" in _finalized_disable_violations(replace(finalized_disable, dealt=1))
    assert "F3" in _finalized_disable_violations(
        replace(finalized_disable, finalized_signal_seen=False)
    )
    assert "F3" in _finalized_disable_violations(
        replace(finalized_disable, armor_effect_active_after=True)
    )

    chain_floor = ChainFloorObservation(
        primary_dealt=3,
        hp_before=1,
        hp_reduced=1,
        hp_after_application=0,
        follow_up_amounts=(1,),
        follow_up_hp_reduced=(1,),
        primary_reset_before_deduction=True,
        all_chain_marks_cleared=True,
        follow_up_count=1,
    )
    assert _chain_floor_violations(chain_floor) == set()
    assert "F4" in _chain_floor_violations(
        replace(chain_floor, hp_reduced=3, hp_after_application=-2)
    )
    assert "F5" in _chain_floor_violations(replace(chain_floor, follow_up_amounts=(3,)))
    assert "F5" in _chain_floor_violations(
        replace(chain_floor, primary_reset_before_deduction=False)
    )
    assert "F5" in _chain_floor_violations(replace(chain_floor, all_chain_marks_cleared=False))


def _test_nodes() -> set[str]:
    nodes: set[str] = set()
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                nodes.add(f"tests/{path.name}::{node.name}")
    return nodes


def test_damage_finalization_evidence_is_linked_and_admission_stays_blocked() -> None:
    data = json.loads(MAP_PATH.read_text(encoding="utf-8"))
    review = next(
        item for item in data["reviews"] if item["id"] == "review.damage-finalization-evidence"
    )
    assert review["obligation"] == "timing:damage-windows"
    assert review["source_locator"].startswith(f"{data['baseline']} sn=118 H/J")
    verification = review["evidence_verification"]
    assert verification["test_module"] == "tests/test_s0_damage_finalization_evidence.py"
    assert {item["id"] for item in review["independent_expectations"]} == {
        "F1",
        "F2",
        "F3",
        "F4",
        "F5",
    }
    assert {item["id"] for item in review["counterfactual_mutations"]} == {
        "FM1",
        "FM2",
        "FM3",
        "FM4",
        "FM5",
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
