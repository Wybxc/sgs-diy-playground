"""Independent conformance evidence for same-timing acquired skill activation."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import InvocationRecord, StateRecord
from sgs.rules.authoring import BoundPlayer, General, OncePerTurn, Skill
from sgs.rules.sdk import (
    ONCE_PER_TURN_COUNTER,
    ContentBundle,
    ContentRegistry,
    ExtensionPackage,
)
from tests.helpers import build_runtime, drive

P1 = PlayerId(1)
TIMING = "test.s0-acquired-skill-timing/check"
GRANT = SkillId("test.s0-acquired-skill-timing/grant")
GRANTED = SkillId("test.s0-acquired-skill-timing/granted")
_CALLS: list[tuple[PlayerId, int, int]] = []


class _Grantor(General):
    id = "test.s0-acquired-skill-timing.grantor"
    name = "s0-acquired-grantor"
    faction = "test"
    max_health = 4

    grant = Skill("同机时授予", id=GRANT)

    @grant.trigger(TIMING)
    async def grant_now(self: BoundPlayer, event: Any) -> None:
        del event
        await self.commit_skill()
        if not self.has_skill(GRANTED):
            await self.grant_skill(GRANTED)


class _HolderTemplate(General):
    id = "test.s0-acquired-skill-timing.holder"
    name = "s0-acquired-holder"
    faction = "test"
    max_health = 4

    granted = Skill("同机时新技能", id=GRANTED)

    @granted.trigger(TIMING, limit=OncePerTurn())
    async def newly_available(self: BoundPlayer, event: Any) -> None:
        del event
        await self.commit_skill()
        await self.set_counter("ticks", self.counter("ticks") + 1)
        _CALLS.append((self.id, self.instance, self.counter("ticks")))


class _Bystander(General):
    id = "test.s0-acquired-skill-timing.bystander"
    name = "s0-acquired-bystander"
    faction = "test"
    max_health = 4


def _bundle() -> ContentBundle:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-acquired-skill-timing",
            version="1",
            generals=(_Grantor, _HolderTemplate, _Bystander),
        ),
        digest="6" * 64,
    )
    return registry.resolve()


@dataclass(frozen=True, slots=True)
class AcquiredSkillObservation:
    grantor_instance: int
    granted_instance: int | None
    first_event_id: int
    first_grant_seq: int | None
    first_opportunity_seq: int | None
    first_committed_seq: int | None
    first_statuses: tuple[str, ...]
    first_event_ids: tuple[int | None, ...]
    first_calls: tuple[tuple[int, int, int], ...]
    first_counter: int
    turn_after_first: int
    second_calls: tuple[tuple[int, int, int], ...]
    second_statuses: tuple[str, ...]
    second_counter: int
    third_calls: tuple[tuple[int, int, int], ...]
    third_statuses: tuple[str, ...]
    third_counter: int
    third_turn: int


def _violations(observation: AcquiredSkillObservation) -> set[str]:
    """Check sn=112 same-timing acquisition plus per-instance turn limits."""

    violations: set[str] = set()
    instance = observation.granted_instance
    if instance is None or instance == observation.grantor_instance:
        violations.add("A1")
        return violations
    if (
        observation.first_grant_seq is None
        or observation.first_opportunity_seq is None
        or observation.first_committed_seq is None
        or not (
            observation.first_grant_seq
            < observation.first_opportunity_seq
            < observation.first_committed_seq
        )
        or observation.first_statuses != ("opportunity", "started", "committed", "completed")
        or set(observation.first_event_ids) != {observation.first_event_id}
    ):
        violations.add("A1")
    expected_first = ((int(P1), instance, 1),)
    if observation.first_calls != expected_first or observation.first_counter != 1:
        violations.add("A2")
    if observation.turn_after_first != 1:
        violations.add("A3")
    if observation.second_calls or observation.second_statuses or observation.second_counter != 1:
        violations.add("A4")
    if (
        observation.third_turn != 2
        or observation.third_calls != ((int(P1), instance, 2),)
        or observation.third_statuses != ("opportunity", "started", "committed", "completed")
        or observation.third_counter != 1
    ):
        violations.add("A5")
    return violations


def _observe_acquired_skill() -> AcquiredSkillObservation:
    _CALLS.clear()
    runtime, _rules, recorder = build_runtime(
        generals=("s0-acquired-grantor", "s0-acquired-bystander"),
        bundle=_bundle(),
    )
    state = runtime.state
    runtime.set_phase_context(1, P1, "play")
    grantor_instance = next(
        grant.instance for grant in state.players[P1].skills if grant.skill == GRANT
    )

    def dispatch() -> Any:
        _CALLS.clear()
        return drive(
            runtime,
            runtime.dispatch(
                TIMING,
                actor=P1,
                targets=(),
                summary="same-timing acquisition evidence window",
            ),
        )

    first_event = dispatch()
    granted_instances = tuple(
        grant.instance for grant in state.players[P1].skills if grant.skill == GRANTED
    )
    granted_instance = granted_instances[0] if len(granted_instances) == 1 else None
    first_calls = tuple(_CALLS)
    first_records = tuple(
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == GRANTED
    )
    grant_records = tuple(
        record
        for record in recorder.records
        if isinstance(record, StateRecord) and record.reason == f"grant skill {GRANTED}"
    )
    first_grant_seq = int(grant_records[0].seq) if len(grant_records) == 1 else None
    first_opportunity_seq = next(
        (int(record.seq) for record in first_records if record.status == "opportunity"),
        None,
    )
    first_committed_seq = next(
        (int(record.seq) for record in first_records if record.status == "committed"),
        None,
    )
    first_counter = (
        runtime.counter(P1, granted_instance, ONCE_PER_TURN_COUNTER)
        if granted_instance is not None
        else 0
    )
    turn_after_first = state.turn_number

    second_event = dispatch()
    second_calls = tuple(_CALLS)
    all_first_ids = {int(record.invocation_id) for record in first_records}
    second_records = tuple(
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord)
        and record.skill == GRANTED
        and int(record.invocation_id) not in all_first_ids
        and record.event_id == second_event.id
    )
    second_statuses = tuple(record.status for record in second_records)
    second_counter = (
        runtime.counter(P1, granted_instance, ONCE_PER_TURN_COUNTER)
        if granted_instance is not None
        else 0
    )

    runtime.set_phase_context(2, P1, "play")
    third_event = dispatch()
    third_calls = tuple(_CALLS)
    third_records = tuple(
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord)
        and record.skill == GRANTED
        and record.event_id == third_event.id
    )
    third_statuses = tuple(record.status for record in third_records)
    third_counter = (
        runtime.counter(P1, granted_instance, ONCE_PER_TURN_COUNTER)
        if granted_instance is not None
        else 0
    )
    assert state.invariant_violations() == []
    return AcquiredSkillObservation(
        grantor_instance=grantor_instance,
        granted_instance=granted_instance,
        first_event_id=int(first_event.id),
        first_grant_seq=first_grant_seq,
        first_opportunity_seq=first_opportunity_seq,
        first_committed_seq=first_committed_seq,
        first_statuses=tuple(record.status for record in first_records),
        first_event_ids=tuple(record.event_id for record in first_records),
        first_calls=first_calls,
        first_counter=first_counter,
        turn_after_first=turn_after_first,
        second_calls=second_calls,
        second_statuses=second_statuses,
        second_counter=second_counter,
        third_calls=third_calls,
        third_statuses=third_statuses,
        third_counter=third_counter,
        third_turn=state.turn_number,
    )


def test_production_same_timing_acquired_skill_runs_and_keeps_its_own_limit() -> None:
    observation = _observe_acquired_skill()

    assert _violations(observation) == set()
    assert observation.granted_instance is not None
    assert observation.granted_instance != observation.grantor_instance
    assert observation.first_grant_seq is not None
    assert observation.first_opportunity_seq is not None
    assert observation.first_committed_seq is not None
    assert (
        observation.first_grant_seq
        < observation.first_opportunity_seq
        < observation.first_committed_seq
    )
    assert observation.first_calls == ((int(P1), observation.granted_instance, 1),)
    assert observation.second_calls == ()
    assert observation.third_calls == ((int(P1), observation.granted_instance, 2),)


def test_acquired_skill_timing_counterfactuals_are_rejected_by_same_oracle() -> None:
    correct = AcquiredSkillObservation(
        grantor_instance=1,
        granted_instance=2,
        first_event_id=40,
        first_grant_seq=101,
        first_opportunity_seq=103,
        first_committed_seq=105,
        first_statuses=("opportunity", "started", "committed", "completed"),
        first_event_ids=(40, 40, 40, 40),
        first_calls=((1, 2, 1),),
        first_counter=1,
        turn_after_first=1,
        second_calls=(),
        second_statuses=(),
        second_counter=1,
        third_calls=((1, 2, 2),),
        third_statuses=("opportunity", "started", "committed", "completed"),
        third_counter=1,
        third_turn=2,
    )
    assert _violations(correct) == set()

    assert "A1" in _violations(replace(correct, granted_instance=1))
    assert "A1" in _violations(replace(correct, first_statuses=(), first_event_ids=()))
    assert "A1" in _violations(
        replace(
            correct,
            first_opportunity_seq=100,
            first_committed_seq=102,
        )
    )
    assert "A2" in _violations(replace(correct, first_calls=((1, 2, 1), (1, 2, 2))))
    assert "A2" in _violations(replace(correct, first_counter=0))
    assert "A3" in _violations(replace(correct, turn_after_first=2))
    assert "A4" in _violations(replace(correct, second_calls=((1, 2, 2),), second_counter=2))
    assert "A5" in _violations(replace(correct, third_calls=(), third_statuses=(), third_counter=0))
    assert "A5" in _violations(replace(correct, third_turn=1))
