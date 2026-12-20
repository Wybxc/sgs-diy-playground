"""Independent checks for shared health/max-health change facts and triggers."""

from __future__ import annotations

from dataclasses import dataclass, replace

from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import EventRecord, InvocationRecord
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.authoring import (
    HEALTH_CHANGED,
    BoundPlayer,
    General,
    HealthChange,
    Skill,
    TriggerActivation,
)
from sgs.rules.domain import ChangeMaxHealth, LoseHealth, RecoverHealth
from sgs.rules.outcome import GameDraw
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.basic import SLASH, BasicCardRules
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime

P1, P2 = PlayerId(1), PlayerId(2)
PROBE = SkillId("test.health-change.probe")


class HealthProbe(General):
    id = "test.health_change_probe"
    name = "health-change-probe"
    faction = "test"
    max_health = 4

    probe_skill = Skill("状态变化观测", id=PROBE)

    @probe_skill.trigger(
        HEALTH_CHANGED.where(
            lambda owner, event: bool(
                event.target == owner.id and (event.health_changed or event.max_health_changed)
            )
        ),
        activation=TriggerActivation.MANDATORY,
    )
    async def draw_after_change(self: BoundPlayer, event: HealthChange) -> None:
        del event
        if self.alive:
            await self.draw(1, message="状态变化观测：摸一张牌")


def _probe_book() -> RuleBook:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.health-change-probe",
            version="1",
            generals=(HealthProbe,),
        ),
        digest="d" * 64,
    )
    return RuleBook(registry.resolve())


@dataclass(frozen=True, slots=True)
class HealthFactObservation:
    before_health: int
    before_max: int
    after_health: int
    after_max: int
    health_delta: int
    max_delta: int
    cause: str
    event_count: int


def _health_fact_expectation(
    before_health: int,
    before_max: int,
    *,
    kind: str,
    delta: int,
) -> HealthFactObservation:
    if kind == "health":
        after_health = before_health + delta
        after_max = before_max
    else:
        after_max = before_max + delta
        after_health = min(before_health, after_max)
    return HealthFactObservation(
        before_health=before_health,
        before_max=before_max,
        after_health=after_health,
        after_max=after_max,
        health_delta=after_health - before_health,
        max_delta=after_max - before_max,
        cause="health_change" if kind == "health" else "max_health_change",
        event_count=1 if (after_health, after_max) != (before_health, before_max) else 0,
    )


def _violations(observed: HealthFactObservation, expected: HealthFactObservation) -> set[str]:
    violations: set[str] = set()
    if (observed.after_health, observed.after_max) != (
        expected.after_health,
        expected.after_max,
    ):
        violations.add("HF1_STATE")
    if (observed.before_health, observed.before_max) != (
        expected.before_health,
        expected.before_max,
    ):
        violations.add("HF2_BEFORE")
    if (observed.health_delta, observed.max_delta) != (
        expected.health_delta,
        expected.max_delta,
    ):
        violations.add("HF3_ACTUAL_DELTAS")
    if observed.cause != expected.cause:
        violations.add("HF4_CAUSE")
    if observed.event_count != expected.event_count:
        violations.add("HF5_GRANULARITY")
    return violations


def test_health_change_oracle_rejects_unclamped_and_split_max_change() -> None:
    expected = _health_fact_expectation(4, 4, kind="max", delta=-1)
    assert expected.after_health == 3 and expected.after_max == 3
    assert _violations(expected, expected) == set()
    assert "HF1_STATE" in _violations(replace(expected, after_health=4), expected)
    assert "HF3_ACTUAL_DELTAS" in _violations(replace(expected, health_delta=0), expected)
    assert "HF5_GRANULARITY" in _violations(replace(expected, event_count=2), expected)


def _run_health_action(
    kind: str,
    delta: int,
    *,
    before_health: int,
    before_max: int,
) -> tuple[HealthFactObservation, int]:
    runtime, rules, recorder, _ids = _runtime(
        {1: (), 2: ()},
        seats=(1, 2),
        triggers=_probe_book(),
    )
    state = runtime.state
    state.players[P1].max_health = before_max
    state.players[P1].health = before_health
    state.players[P1].skills.append(SkillGrant(1, PROBE))
    if kind == "health":
        action = LoseHealth(target=P1, amount=-delta, reason="probe health loss").bind(
            rules.context
        )
    elif kind == "recover":
        action = RecoverHealth(target=P1, amount=delta, reason="probe recovery").bind(rules.context)
    else:
        action = ChangeMaxHealth(target=P1, delta=delta, reason="probe max change").bind(
            rules.context
        )
    drive(runtime, action)
    facts = [
        HealthChange.from_payload(record.payload)
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == "health.changed"
    ]
    assert len(facts) == 1
    fact = facts[0]
    observation = HealthFactObservation(
        before_health=fact.health_before,
        before_max=fact.max_health_before,
        after_health=fact.health_after,
        after_max=fact.max_health_after,
        health_delta=fact.health_delta,
        max_delta=fact.max_health_delta,
        cause=fact.cause,
        event_count=len(facts),
    )
    draws = [
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == "cards_drawn"
    ]
    return observation, len(draws)


def test_max_health_change_clamps_and_emits_one_actual_delta_fact() -> None:
    for before_health, before_max, delta in ((4, 4, -1), (2, 4, -3), (2, 4, 1)):
        expected = _health_fact_expectation(before_health, before_max, kind="max", delta=delta)
        observed, draws = _run_health_action(
            "max",
            delta,
            before_health=before_health,
            before_max=before_max,
        )
        assert _violations(observed, expected) == set()
        assert draws == 1


def test_health_loss_and_recovery_emit_separate_actual_delta_facts() -> None:
    loss_expected = _health_fact_expectation(3, 4, kind="health", delta=-1)
    loss_observed, loss_draws = _run_health_action("health", -1, before_health=3, before_max=4)
    assert _violations(loss_observed, loss_expected) == set()
    assert loss_draws == 1

    recover_expected = _health_fact_expectation(2, 4, kind="health", delta=1)
    recover_observed, recover_draws = _run_health_action(
        "recover", 1, before_health=2, before_max=4
    )
    assert _violations(recover_observed, recover_expected) == set()
    assert recover_draws == 1


def test_zero_health_change_and_other_players_do_not_open_owner_trigger() -> None:
    runtime, _rules, recorder, _ids = _runtime(
        {1: (), 2: ()},
        seats=(1, 2),
        triggers=_probe_book(),
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, PROBE))

    drive(runtime, runtime.change_health_effect(P1, 0, reason="probe no-op"))
    assert state.hand(P1) == ()
    assert not [
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == "health.changed"
    ]
    assert not [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == PROBE
    ]

    run_other = drive(runtime, runtime.change_health_effect(P2, -1, reason="probe other"))
    assert run_other == 3
    assert state.hand(P1) == ()
    assert not [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == PROBE
    ]


def test_nested_damage_health_change_is_causal_before_damage_after() -> None:
    runtime, _rules, recorder, _ids = _runtime(
        {1: (), 2: (SLASH,)},
        seats=(1, 2),
        triggers=_probe_book(),
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, PROBE))
    slash = state.hand(P2)[0]
    enter_play(runtime, P2, 1)

    outcome = drive(runtime, BasicCardRules(runtime).use_slash(P2, slash, P1))

    assert outcome.damage is not None and outcome.damage.dealt == 1
    assert len(state.hand(P1)) == 1
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    health_event = next(record for record in events if record.timing == "health.changed")
    drawn_event = next(record for record in events if record.timing == "cards_drawn")
    damage_after = next(record for record in events if record.timing == "damage.after")
    assert health_event.seq < drawn_event.seq < damage_after.seq
    assert drawn_event.parent == health_event.id
    assert health_event.payload["health_delta"] == -1


def test_max_health_zero_emits_change_then_unrescuable_direct_death() -> None:
    runtime, rules, recorder, _ids = _runtime(
        {1: (), 2: ()},
        seats=(1, 2),
        triggers=_probe_book(),
    )
    state = runtime.state
    state.players[P1].max_health = 1
    state.players[P1].health = 1
    state.players[P1].skills.append(SkillGrant(1, PROBE))

    drive(
        runtime,
        ChangeMaxHealth(target=P1, delta=-1, reason="probe max health zero").bind(rules.context),
    )

    assert not state.players[P1].alive
    assert (state.players[P1].health, state.players[P1].max_health) == (0, 0)
    assert state.hand(P1) == ()
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    health_event = next(record for record in events if record.timing == "health.changed")
    drawn_event = next(record for record in events if record.timing == "cards_drawn")
    death_event = next(record for record in events if record.timing == "death")
    assert health_event.seq < drawn_event.seq < death_event.seq
    assert health_event.payload["alive"] is True
    assert health_event.payload["health_delta"] == -1
    assert health_event.payload["max_health_delta"] == -1
    assert death_event.payload["source"] is None
    assert not any(record.timing == "dying.enter" for record in events)


def test_terminal_during_max_zero_change_absorbed_before_direct_death() -> None:
    runtime, rules, recorder, _ids = _runtime(
        {1: (), 2: ()},
        seats=(1, 2),
        triggers=_probe_book(),
    )
    state = runtime.state
    state.players[P1].max_health = 1
    state.players[P1].health = 1
    state.players[P1].skills.append(SkillGrant(1, PROBE))
    exhausted = state.cards_in(ZoneRef(ZoneKind.DECK))
    state.move_cards(exhausted, ZoneRef(ZoneKind.HAND, P2))

    result = drive(
        runtime,
        ChangeMaxHealth(target=P1, delta=-1, reason="probe terminal max zero").bind(rules.context),
    )

    assert isinstance(result, GameDraw)
    assert (state.players[P1].health, state.players[P1].max_health) == (0, 0)
    assert state.players[P1].alive
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    assert len([record for record in events if record.timing == "health.changed"]) == 1
    assert not any(record.timing == "death" for record in events)
    assert not any(record.timing == "dying.enter" for record in events)


def test_terminal_during_health_change_trigger_absorbs_parent_continuation() -> None:
    runtime, rules, recorder, _ids = _runtime(
        {1: (), 2: ()},
        seats=(1, 2),
        triggers=_probe_book(),
    )
    state = runtime.state
    state.players[P1].health = 2
    state.players[P1].skills.append(SkillGrant(1, PROBE))
    exhausted = state.cards_in(ZoneRef(ZoneKind.DECK))
    state.move_cards(exhausted, ZoneRef(ZoneKind.HAND, P2))

    async def program() -> None:
        await LoseHealth(target=P1, amount=1, reason="probe terminal draw").bind(rules.context)
        await RecoverHealth(target=P1, amount=1, reason="probe unreachable recovery").bind(
            rules.context
        )

    result = drive(runtime, program())

    assert isinstance(result, GameDraw)
    assert runtime.terminal == result
    assert state.players[P1].health == 1
    assert state.players[P1].alive
    assert state.hand(P1) == ()
    drawn = [
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == "cards_drawn"
    ]
    assert drawn == []
    assert not [
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == "healed"
    ]
