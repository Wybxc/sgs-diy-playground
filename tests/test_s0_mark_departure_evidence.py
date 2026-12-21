"""Independent evidence for skill mark provenance and leave-field cleanup."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

import pytest

from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import EventRecord, StateRecord
from sgs.engine.state import MarkSource
from sgs.rules.authoring import (
    BoundPlayer,
    General,
    InvocationClosedError,
    RuleViolation,
    Skill,
    mark,
    set_mark,
)
from sgs.rules.domain.context import RuleContext
from sgs.rules.domain.player import PlayerRef
from sgs.rules.domain.skill import ReadOnlySkillContext
from sgs.rules.sdk import ContentBundle, ContentRegistry, ExtensionPackage
from tests.helpers import build_runtime, drive

P1, P2 = PlayerId(1), PlayerId(2)
MARK_NAMESPACE = "test.s0-mark-departure"
GIVER_SKILL = SkillId("test.s0-mark-departure/emblem")
HOLDER_SKILL = SkillId("test.s0-mark-departure/holder")
GIVER_WINDOW = "test.s0-mark-departure/bestow"
HOLDER_WINDOW = "test.s0-mark-departure/hold"
_READBACK: list[tuple[int, int]] = []
_CLOSED_BINDINGS: list[BoundPlayer] = []


class _MarkGiver(General):
    id = "test.s0-mark-departure.giver"
    name = "s0-mark-giver"
    faction = "test"
    max_health = 4

    emblem = Skill("授印", id=GIVER_SKILL)

    @emblem.trigger(GIVER_WINDOW)
    async def bestow_marks(self: BoundPlayer, event: Any) -> None:
        del event
        await self.commit_skill()
        other = self.player(P2)
        await set_mark(self, "own_poison", 2, namespace=MARK_NAMESPACE)
        await set_mark(other, "bound_gift", 3, namespace=MARK_NAMESPACE)
        _READBACK.append(
            (
                mark(self, "own_poison", namespace=MARK_NAMESPACE),
                mark(other, "bound_gift", namespace=MARK_NAMESPACE),
            )
        )
        _CLOSED_BINDINGS.append(self)


class _MarkHolder(General):
    id = "test.s0-mark-departure.holder"
    name = "s0-mark-holder"
    faction = "test"
    max_health = 4

    holder = Skill("纳印", id=HOLDER_SKILL)

    @holder.trigger(HOLDER_WINDOW)
    async def assign_own_mark(self: BoundPlayer, event: Any) -> None:
        del event
        await self.commit_skill()
        await set_mark(self, "other_bound", 4, namespace=MARK_NAMESPACE)


def _bundle() -> ContentBundle:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-mark-departure",
            version="1",
            generals=(_MarkGiver, _MarkHolder),
        ),
        digest="f" * 64,
    )
    return registry.resolve()


@dataclass(frozen=True, slots=True)
class MarkDepartureObservation:
    dead_own_marks_cleared: tuple[tuple[str, bool], ...]
    dead_skill_granted_marks_cleared: tuple[tuple[str, bool], ...]
    unrelated_living_marks: tuple[tuple[str, int], ...]
    living_source_mark_preserved: bool
    readback_before_death: tuple[tuple[int, int], ...]
    provenance_exact: bool
    raw_marks_unattributed: bool
    snapshot_shows_sources: bool
    closed_scope_rejected: bool
    cleanup_before_death_event: bool
    death_fact_present: bool


def _departure_violations(observation: MarkDepartureObservation) -> set[str]:
    """Derive sn=118 O leave-field I.c constraints without calling cleanup code."""

    violations: set[str] = set()
    if any(not cleared for _name, cleared in observation.dead_own_marks_cleared):
        violations.add("M1_OWN_MARKS")
    if any(not cleared for _name, cleared in observation.dead_skill_granted_marks_cleared):
        violations.add("M2_SKILL_GRANTED_MARKS")
    if dict(observation.unrelated_living_marks) != {
        "core_chain": 1,
        "other_bound": 4,
    }:
        violations.add("M3_UNRELATED_LIVING_MARKS")
    if not observation.living_source_mark_preserved:
        violations.add("M3_UNRELATED_LIVING_MARKS")
    if observation.readback_before_death != ((2, 3),):
        violations.add("M4_AUTHOR_READBACK")
    if not observation.provenance_exact or not observation.raw_marks_unattributed:
        violations.add("M4_PROVENANCE")
    if not observation.snapshot_shows_sources:
        violations.add("M4_TRACE_FACT")
    if not observation.closed_scope_rejected:
        violations.add("M5_CLOSED_SCOPE")
    if not observation.cleanup_before_death_event:
        violations.add("M6_LEAVE_FIELD_ORDER")
    if not observation.death_fact_present:
        violations.add("M7_DEATH_FACT")
    return violations


def _production_observation() -> MarkDepartureObservation:
    _READBACK.clear()
    _CLOSED_BINDINGS.clear()
    runtime, _rules, recorder = build_runtime(
        generals=("s0-mark-giver", "s0-mark-holder"),
        bundle=_bundle(),
    )
    state = runtime.state
    runtime.set_phase_context(1, P1, "play")

    # Core status marks have no author provenance and live on the holder.
    runtime.set_mark(P2, MARK_NAMESPACE, "core_chain", 1)
    runtime.set_mark(P1, MARK_NAMESPACE, "own_core", 1)
    drive(
        runtime,
        runtime.dispatch(
            HOLDER_WINDOW,
            actor=P2,
            targets=(P2,),
            summary="s0 mark departure holder window",
        ),
    )
    drive(
        runtime,
        runtime.dispatch(
            GIVER_WINDOW,
            actor=P1,
            targets=(P1,),
            summary="s0 mark departure giver window",
        ),
    )

    giver_instance = state.players[P1].skills[0].instance
    holder_instance = state.players[P2].skills[0].instance
    expected_sources = {
        (P1, MARK_NAMESPACE, "own_poison"): MarkSource(P1, GIVER_SKILL, giver_instance),
        (P2, MARK_NAMESPACE, "bound_gift"): MarkSource(P1, GIVER_SKILL, giver_instance),
        (P2, MARK_NAMESPACE, "other_bound"): MarkSource(P2, HOLDER_SKILL, holder_instance),
    }
    provenance_exact = state.mark_sources == expected_sources
    raw_marks_unattributed = all(
        (player, MARK_NAMESPACE, name) not in state.mark_sources
        for player, name in ((P2, "core_chain"), (P1, "own_core"))
    )
    snapshot_rows = state.snapshot()["mark_sources"]
    snapshot_shows_sources = [
        int(P2),
        MARK_NAMESPACE,
        "bound_gift",
        int(P1),
        str(GIVER_SKILL),
        giver_instance,
    ] in snapshot_rows

    closed = _CLOSED_BINDINGS[0]
    closed_rejected = False
    try:
        set_mark(closed, "late", 1, namespace=MARK_NAMESPACE)
        mark(closed, "own_poison", namespace=MARK_NAMESPACE)
    except InvocationClosedError:
        closed_rejected = True

    cleanup_start = len(recorder.records)
    outcome = drive(runtime, RuleContext.wrap(runtime).damage(P2, P1, 4))
    assert outcome.dealt == 4

    death_events = [
        record
        for record in recorder.records[cleanup_start:]
        if isinstance(record, EventRecord) and record.timing == "death"
    ]
    assert len(death_events) == 1
    death_event = death_events[0]
    death_fact_present = not state.players[P1].alive and death_event.targets == (P1,)

    dead_own = (
        ("own_poison", runtime.mark(P1, MARK_NAMESPACE, "own_poison") == 0),
        ("own_core", runtime.mark(P1, MARK_NAMESPACE, "own_core") == 0),
    )
    dead_source_marks = (("bound_gift", runtime.mark(P2, MARK_NAMESPACE, "bound_gift") == 0),)
    unrelated_living = (
        ("core_chain", runtime.mark(P2, MARK_NAMESPACE, "core_chain")),
        ("other_bound", runtime.mark(P2, MARK_NAMESPACE, "other_bound")),
    )
    living_source_mark_preserved = (
        state.mark_sources.get((P2, MARK_NAMESPACE, "other_bound"))
        == expected_sources[(P2, MARK_NAMESPACE, "other_bound")]
    )

    clear_records = [
        record
        for record in recorder.records[cleanup_start:]
        if isinstance(record, StateRecord) and record.reason == "clear departed marks"
    ]
    cleanup_sections = {
        operation.path[0]
        for record in clear_records
        for operation in record.operations
        if operation.path
    }
    unrelated_mark_records = [
        record
        for record in recorder.records[cleanup_start:]
        if isinstance(record, StateRecord)
        and record.reason in {"set mark core_chain", "set mark other_bound"}
    ]
    cleanup_before_death = (
        len(clear_records) == 1
        and {"marks", "mark_sources", "mark_contributions"} <= cleanup_sections
        and clear_records[0].seq < death_event.seq
        and not unrelated_mark_records
    )
    assert state.invariant_violations() == []
    return MarkDepartureObservation(
        dead_own_marks_cleared=dead_own,
        dead_skill_granted_marks_cleared=dead_source_marks,
        unrelated_living_marks=unrelated_living,
        living_source_mark_preserved=living_source_mark_preserved,
        readback_before_death=tuple(_READBACK),
        provenance_exact=provenance_exact,
        raw_marks_unattributed=raw_marks_unattributed,
        snapshot_shows_sources=snapshot_shows_sources,
        closed_scope_rejected=closed_rejected,
        cleanup_before_death_event=cleanup_before_death,
        death_fact_present=death_fact_present,
    )


def test_skill_mark_departure_clears_own_and_dead_skill_marks_only() -> None:
    observation = _production_observation()

    assert _departure_violations(observation) == set()
    assert observation.readback_before_death == ((2, 3),)
    assert observation.unrelated_living_marks == (("core_chain", 1), ("other_bound", 4))
    assert observation.provenance_exact and observation.raw_marks_unattributed
    assert observation.snapshot_shows_sources and observation.closed_scope_rejected
    assert observation.cleanup_before_death_event and observation.death_fact_present


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (
            {"dead_own_marks_cleared": (("own_poison", False), ("own_core", True))},
            "M1_OWN_MARKS",
        ),
        (
            {"dead_skill_granted_marks_cleared": (("bound_gift", False),)},
            "M2_SKILL_GRANTED_MARKS",
        ),
        (
            {"unrelated_living_marks": (("core_chain", 0), ("other_bound", 4))},
            "M3_UNRELATED_LIVING_MARKS",
        ),
        ({"provenance_exact": False}, "M4_PROVENANCE"),
        ({"snapshot_shows_sources": False}, "M4_TRACE_FACT"),
        ({"closed_scope_rejected": False}, "M5_CLOSED_SCOPE"),
        ({"cleanup_before_death_event": False}, "M6_LEAVE_FIELD_ORDER"),
        ({"death_fact_present": False}, "M7_DEATH_FACT"),
    ],
)
def test_mark_departure_counterfactuals_are_rejected(change: dict[str, Any], expected: str) -> None:
    correct = _production_observation()
    assert _departure_violations(replace(correct, **change)) == {expected}


def test_mark_provenance_rejects_forgery_and_readonly_binding() -> None:
    runtime, _rules, recorder = build_runtime(
        generals=("s0-mark-giver", "s0-mark-holder"),
        bundle=_bundle(),
    )
    state = runtime.state
    before = state.snapshot()
    records = len(recorder.records)
    forged = MarkSource(P1, GIVER_SKILL, state.players[P1].skills[0].instance)
    with pytest.raises(ValueError, match="active skill invocation"):
        runtime.set_mark(P2, MARK_NAMESPACE, "forged", 1, source=forged)
    with pytest.raises(RuleViolation, match="active skill invocation"):
        drive(
            runtime,
            runtime.set_mark_effect(P2, MARK_NAMESPACE, "forged", 1, source=forged),
        )
    assert state.snapshot() == before and len(recorder.records) == records

    read_only = ReadOnlySkillContext(
        state,
        owner=P1,
        skill=GIVER_SKILL,
        instance=state.players[P1].skills[0].instance,
    )
    bound = BoundPlayer(PlayerRef(P2), read_only)
    assert mark(bound, "bound_gift", namespace=MARK_NAMESPACE) == 0
    with pytest.raises(InvocationClosedError, match="read-only"):
        set_mark(bound, "bound_gift", 1, namespace=MARK_NAMESPACE)
