"""Independent conformance evidence for absorbing production terminal results."""

from __future__ import annotations

import ast
import importlib
import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, cast

import pytest

from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord
from sgs.effects import Completed, Terminated
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.experiment import evaluate_admission, load_candidate_catalog, load_ledger
from sgs.rules.authoring import BoundPlayer, General, PlayerRef, trigger
from sgs.rules.domain import RuleViolation
from sgs.rules.domain.interpreter import run_rule_program
from sgs.rules.identity import Victory, VictoryReason, WinningSide
from sgs.rules.sdk import ContentBundle, ContentRegistry, ExtensionPackage
from sgs.rules.sdk.registry import RuleBook
from sgs.rules.standard_military.identity import (
    IDENTITY_VICTORY_EVENT,
    identity_victory,
)
from tests.helpers import enter_play
from tests.test_standard_military_identity_rules import (
    P1,
    P2,
    P4,
    P8,
    REBELS,
    _events,
    _identity_runtime,
)

ROOT = Path(__file__).resolve().parents[1]
S0 = ROOT / "rulesets" / "standard-military" / "s0"
MAP_PATH = S0 / "review-map.candidate.json"


def _bundle(*classes: type[General]) -> ContentBundle:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-terminal-evidence",
            version="1",
            generals=classes,
        ),
        digest="8" * 64,
    )
    return registry.resolve()


async def _dispatch(runtime: Any, timing: str, *, actor: PlayerId, summary: str) -> Any:
    return await runtime.dispatch(timing, actor=actor, targets=(), summary=summary)


@dataclass(frozen=True, slots=True)
class TerminalObservation:
    victory_event_count: int
    victory_status: str
    outer_event_status: str
    outer_invocation_status: str
    outer_continued: bool
    outer_decision_count: int
    decisions_after_terminal: int
    semantic_events_after_terminal: int
    cleanup_ran: bool
    cleanup_semantics_unchanged: bool
    processing_and_effects_closed: bool
    post_terminal_program_rejected_cleanly: bool
    outcome_matches_terminal: bool


def _terminal_violations(observation: TerminalObservation) -> set[str]:
    """Check distilled sn=118 O terminal absorption constraints."""

    violations: set[str] = set()
    if (
        observation.victory_event_count != 1
        or observation.victory_status != "completed"
        or not observation.outcome_matches_terminal
    ):
        violations.add("T1")
    if (
        observation.outer_continued
        or observation.outer_event_status != "terminated"
        or observation.outer_invocation_status != "terminated"
    ):
        violations.add("T2")
    if observation.outer_decision_count or observation.decisions_after_terminal:
        violations.add("T2")
    if observation.semantic_events_after_terminal:
        violations.add("T2")
    if (
        not observation.cleanup_ran
        or not observation.cleanup_semantics_unchanged
        or not observation.processing_and_effects_closed
    ):
        violations.add("T3")
    if not observation.post_terminal_program_rejected_cleanly:
        violations.add("T4")
    return violations


@dataclass(frozen=True, slots=True)
class FaultObservation:
    runtime_has_no_terminal: bool
    invocation_statuses: tuple[str, ...]
    event_status: str
    terminated_records: int


def _fault_violations(observation: FaultObservation) -> set[str]:
    violations: set[str] = set()
    if not observation.runtime_has_no_terminal:
        violations.add("F1")
    if observation.invocation_statuses != ("opportunity", "started", "failed"):
        violations.add("F2")
    if observation.event_status != "failed" or observation.terminated_records:
        violations.add("F2")
    return violations


@dataclass(frozen=True, slots=True)
class ParticipantDeathObservation:
    runtime_has_no_terminal: bool
    participant_dead: bool
    outer_continued: bool
    outer_draw_recorded: bool
    outer_event_status: str
    outer_invocation_status: str


def _participant_death_violations(observation: ParticipantDeathObservation) -> set[str]:
    violations: set[str] = set()
    if not observation.runtime_has_no_terminal or not observation.participant_dead:
        violations.add("D1")
    if not observation.outer_continued or not observation.outer_draw_recorded:
        violations.add("D2")
    if (
        observation.outer_event_status != "completed"
        or observation.outer_invocation_status != "completed"
    ):
        violations.add("D2")
    return violations


def test_terminal_halts_outer_continuation_and_closes_frames_without_fake_success() -> None:
    skill = SkillId("test.s0-evidence.terminal_chain")
    timing = "test.s0-evidence.terminal_chain"
    calls: list[str] = []

    class TerminalChain(General):
        id = "test.s0-evidence.terminal_chain"
        name = "terminal-chain"
        faction = "test"
        max_health = 4

        @trigger(skill, "terminal chain", timing)
        async def watch(self: BoundPlayer, _event: Any) -> None:
            calls.append("outer:start")
            try:
                await self.commit_skill()
                await self.damage(PlayerRef(P1), 4)
                calls.append("outer:resumed")
                await self.confirm("must not ask", key="outer.decision")
            finally:
                calls.append("outer:finally")
                try:
                    await self.draw(1)
                except BaseException:
                    calls.append("cleanup:effect-blocked")
                    calls.append("cleanup:mutation-attempt")
                    cast(Any, self._context)._engine.change_health(
                        P2, -1, reason="post-terminal cleanup mutation"
                    )

    runtime, rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    runtime.change_health(P1, -4, reason="test setup")
    runtime.grant_skill(P8, skill)
    runtime.triggers = RuleBook(_bundle(TerminalChain))
    enter_play(runtime, P1, 1)
    hand_before = state.hand(P8)
    health_before = state.players[P2].health

    outcome = run_rule_program(
        runtime,
        _dispatch(runtime, timing, actor=P8, summary="terminal evidence outer event"),
    )

    victory = Victory(WinningSide.REBELS, REBELS, VictoryReason.REBELS_ON_LORD_DEATH)
    records = list(recorder.records)
    events = _events(recorder)
    victory_events = [event for event in events if event.timing == IDENTITY_VICTORY_EVENT]
    terminal_seq = victory_events[0].seq
    outer_invocation = [
        record
        for record in records
        if isinstance(record, InvocationRecord) and record.skill == skill
    ][-1]
    outer_event = next(
        event
        for event in events
        if event.timing == timing and event.summary == "terminal evidence outer event"
    )
    semantic_after = [
        record
        for record in records
        if record.seq > terminal_seq
        and (
            (isinstance(record, EventRecord) and record.status != "terminated")
            or isinstance(record, DecisionRecord)
        )
    ]

    before_snapshot = state.snapshot()
    before_count = len(recorder.records)
    rejected_cleanly = False
    with pytest.raises(RuleViolation, match="settlement is closed"):
        run_rule_program(
            runtime,
            _dispatch(runtime, timing, actor=P8, summary="post-terminal attempt"),
        )
    rejected_cleanly = state.snapshot() == before_snapshot and len(recorder.records) == before_count

    observation = TerminalObservation(
        victory_event_count=len(victory_events),
        victory_status=victory_events[0].status,
        outer_event_status=outer_event.status,
        outer_invocation_status=outer_invocation.status,
        outer_continued="outer:resumed" in calls,
        outer_decision_count=sum(
            int(isinstance(record, DecisionRecord) and "outer.decision" in record.context)
            for record in records
        ),
        decisions_after_terminal=sum(
            int(isinstance(record, DecisionRecord) and record.seq > terminal_seq)
            for record in records
        ),
        semantic_events_after_terminal=len(semantic_after),
        cleanup_ran="outer:finally" in calls and "cleanup:effect-blocked" in calls,
        cleanup_semantics_unchanged=(
            state.hand(P8) == hand_before and state.players[P2].health == health_before
        ),
        processing_and_effects_closed=(
            state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
            and rules.context.resolutions.stack == ()
        ),
        post_terminal_program_rejected_cleanly=rejected_cleanly,
        outcome_matches_terminal=(
            outcome == Terminated(victory)
            and runtime.terminal == victory
            and identity_victory(runtime) == victory
        ),
    )

    assert _terminal_violations(observation) == set(), observation
    assert calls == [
        "outer:start",
        "outer:finally",
        "cleanup:effect-blocked",
        "cleanup:mutation-attempt",
    ]
    stages = [
        record.status
        for record in records
        if isinstance(record, InvocationRecord) and record.skill == skill
    ]
    assert stages == ["opportunity", "started", "committed", "terminated"]
    assert state.invariant_violations() == []


def test_terminal_counterfactual_mutations_are_rejected_by_same_oracle() -> None:
    correct = TerminalObservation(
        victory_event_count=1,
        victory_status="completed",
        outer_event_status="terminated",
        outer_invocation_status="terminated",
        outer_continued=False,
        outer_decision_count=0,
        decisions_after_terminal=0,
        semantic_events_after_terminal=0,
        cleanup_ran=True,
        cleanup_semantics_unchanged=True,
        processing_and_effects_closed=True,
        post_terminal_program_rejected_cleanly=True,
        outcome_matches_terminal=True,
    )
    assert _terminal_violations(correct) == set()
    assert "T1" in _terminal_violations(replace(correct, victory_event_count=2))
    assert "T2" in _terminal_violations(replace(correct, outer_continued=True))
    assert "T2" in _terminal_violations(replace(correct, outer_invocation_status="completed"))
    assert "T2" in _terminal_violations(replace(correct, outer_decision_count=1))
    assert "T2" in _terminal_violations(replace(correct, semantic_events_after_terminal=1))
    assert "T3" in _terminal_violations(replace(correct, cleanup_ran=False))
    assert "T3" in _terminal_violations(replace(correct, cleanup_semantics_unchanged=False))
    assert "T3" in _terminal_violations(replace(correct, processing_and_effects_closed=False))
    assert "T4" in _terminal_violations(
        replace(correct, post_terminal_program_rejected_cleanly=False)
    )

    fault = FaultObservation(True, ("opportunity", "started", "failed"), "failed", 0)
    assert _fault_violations(fault) == set()
    assert "F1" in _fault_violations(replace(fault, runtime_has_no_terminal=False))
    assert "F2" in _fault_violations(replace(fault, invocation_statuses=("completed",)))
    assert "F2" in _fault_violations(replace(fault, terminated_records=1))

    death = ParticipantDeathObservation(True, True, True, True, "completed", "completed")
    assert _participant_death_violations(death) == set()
    assert "D1" in _participant_death_violations(replace(death, runtime_has_no_terminal=False))
    assert "D2" in _participant_death_violations(replace(death, outer_continued=False))
    assert "D2" in _participant_death_violations(replace(death, outer_draw_recorded=False))


def test_author_fault_is_not_absorbed_as_terminal_and_nonterminal_death_continues_outer() -> None:
    fault_skill = SkillId("test.s0-evidence.fault")
    fault_timing = "test.s0-evidence.fault"

    class Fault(General):
        id = "test.s0-evidence.fault"
        name = "fault"
        faction = "test"
        max_health = 4

        @trigger(fault_skill, "fault", fault_timing)
        async def watch(self: BoundPlayer, _event: Any) -> None:
            raise RuntimeError("author evidence fault")

    runtime, _rules, recorder, _ids = _identity_runtime({})
    runtime.grant_skill(P8, fault_skill)
    runtime.triggers = RuleBook(_bundle(Fault))
    enter_play(runtime, P1, 1)
    with pytest.raises(RuntimeError, match="author evidence fault"):
        run_rule_program(
            runtime,
            _dispatch(runtime, fault_timing, actor=P8, summary="fault evidence event"),
        )
    records = list(recorder.records)
    events = _events(recorder)
    fault_observation = FaultObservation(
        runtime_has_no_terminal=runtime.terminal is None and identity_victory(runtime) is None,
        invocation_statuses=tuple(
            record.status
            for record in records
            if isinstance(record, InvocationRecord) and record.skill == fault_skill
        ),
        event_status=next(event.status for event in events if event.timing == fault_timing),
        terminated_records=sum(
            int(
                (isinstance(record, EventRecord) and record.status == "terminated")
                or (isinstance(record, InvocationRecord) and record.status == "terminated")
            )
            for record in records
        ),
    )
    assert _fault_violations(fault_observation) == set()

    death_skill = SkillId("test.s0-evidence.nonterminal_death")
    death_timing = "test.s0-evidence.nonterminal_death"
    continued: list[int] = []

    class ContinueAfterDeath(General):
        id = "test.s0-evidence.nonterminal_death"
        name = "continue-after-death"
        faction = "test"
        max_health = 4

        @trigger(death_skill, "continue after death", death_timing)
        async def watch(self: BoundPlayer, _event: Any) -> None:
            await self.commit_skill()
            await self.damage(PlayerRef(P4), 4)
            drawn = await self.draw(1, message="outer unrelated draw")
            continued.append(len(drawn))

    runtime, _rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    runtime.grant_skill(P8, death_skill)
    runtime.triggers = RuleBook(_bundle(ContinueAfterDeath))
    enter_play(runtime, P1, 1)
    outcome = run_rule_program(
        runtime,
        _dispatch(runtime, death_timing, actor=P8, summary="nonterminal outer event"),
    )
    records = list(recorder.records)
    events = _events(recorder)
    death_observation = ParticipantDeathObservation(
        runtime_has_no_terminal=runtime.terminal is None and identity_victory(runtime) is None,
        participant_dead=not state.players[P4].alive,
        outer_continued=continued == [1],
        outer_draw_recorded=any(
            event.timing == "cards_drawn" and event.actor == P8 and event.payload.get("count") == 1
            for event in events
        ),
        outer_event_status=next(event.status for event in events if event.timing == death_timing),
        outer_invocation_status=[
            record.status
            for record in records
            if isinstance(record, InvocationRecord) and record.skill == death_skill
        ][-1],
    )
    assert isinstance(outcome, Completed)
    assert not state.players[P4].alive
    assert _participant_death_violations(death_observation) == set(), death_observation


def _test_nodes() -> set[str]:
    nodes: set[str] = set()
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                nodes.add(f"tests/{path.name}::{node.name}")
    return nodes


def test_terminal_absorption_evidence_is_linked_and_admission_stays_blocked() -> None:
    data = json.loads(MAP_PATH.read_text(encoding="utf-8"))
    review = next(
        item for item in data["reviews"] if item["id"] == "review.terminal-absorption-evidence"
    )
    assert review["obligation"] == "timing:death-and-terminal"
    assert review["source_locator"].startswith(f"{data['baseline']} sn=118 O")
    verification = review["evidence_verification"]
    assert verification["test_module"] == "tests/test_s0_terminal_absorption_evidence.py"
    assert {item["id"] for item in review["independent_expectations"]} == {
        "T1",
        "T2",
        "T3",
        "T4",
        "F1",
        "F2",
        "D1",
        "D2",
    }
    assert {item["id"] for item in review["counterfactual_mutations"]} == {
        "TM1",
        "TM2",
        "TM3",
        "FM1",
        "DM1",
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
    assert verification["admission"] == {
        "status": "blocked",
        "formal_covered": False,
        "reason": (
            "ruleset remains candidate-not-locked; candidate obligation evidence "
            "does not change the 130-required/0-covered admission report"
        ),
    }
