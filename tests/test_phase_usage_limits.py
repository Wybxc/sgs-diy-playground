"""Phase-scoped usage declarations follow concrete phase instances."""

from __future__ import annotations

from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import DeleteValue, InvocationRecord, StateRecord
from sgs.rules.authoring import (
    DAMAGE_AFTER,
    BoundPlayer,
    Damage,
    General,
    OncePerPhase,
    TriggerActivation,
    active,
    trigger,
)
from sgs.rules.domain import RuleContext
from sgs.rules.sdk import (
    ONCE_PER_PHASE_COUNTER,
    ContentBundle,
    ContentRegistry,
    ExtensionPackage,
)
from tests.helpers import build_runtime, drive

P1 = PlayerId(1)
P2 = PlayerId(2)


def _bundle(*classes: type[General]) -> ContentBundle:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.phase-usage-limits",
            version="1",
            generals=classes,
        ),
        digest="e" * 64,
    )
    return registry.resolve()


class _Bystander(General):
    id = "test.phase_usage_limits.bystander"
    name = "bystander"
    faction = "test"
    max_health = 4


def test_once_per_phase_active_resets_for_a_repeated_phase_in_the_same_turn() -> None:
    skill = SkillId("test.phase_usage_limits.active")
    uses: list[PlayerId] = []

    class PhaseLimitedActive(General):
        id = "test.phase_usage_limits.active_probe"
        name = "phase-limited-active"
        faction = "test"
        max_health = 4

        @active(
            skill,
            "phase-limited active",
            offer="探针：每个阶段限一次",
            when=lambda self: self.is_play_phase(),
            limit=OncePerPhase(),
        )
        async def use(self: BoundPlayer) -> None:
            uses.append(self.id)

    runtime, rules, recorder = build_runtime(
        generals=("phase-limited-active", "bystander"),
        bundle=_bundle(PhaseLimitedActive, _Bystander),
    )

    def activate() -> None:
        requests = rules.active_requests(runtime, runtime.state, P1)
        assert len(requests) == 1
        instance, definition, request = requests[0]
        assert definition.active is not None
        drive(runtime, definition.active.execute(runtime, P1, instance, request))

    runtime.set_phase_context(1, P1, "play")
    activate()
    assert uses == [P1]
    assert runtime.counter(P1, 1, ONCE_PER_PHASE_COUNTER) == 1
    assert runtime.state.usage_scopes[(P1, 1, ONCE_PER_PHASE_COUNTER)] == ("phase", 1)
    assert rules.active_requests(runtime, runtime.state, P1) == ()

    runtime.set_phase_context(1, P1, "end")
    assert runtime.counter(P1, 1, ONCE_PER_PHASE_COUNTER) == 0
    assert rules.active_requests(runtime, runtime.state, P1) == ()
    cleared = [
        record
        for record in recorder.ordered()
        if isinstance(record, StateRecord)
        and record.reason == f"set counter {ONCE_PER_PHASE_COUNTER}"
        and record.invocation_id is None
        and any(isinstance(operation, DeleteValue) for operation in record.operations)
    ]
    assert len(cleared) == 1

    # The repeated play phase keeps turn id 1 but is a distinct phase instance.
    runtime.set_phase_context(1, P1, "play")
    assert runtime.state.turn_number == 1
    activate()
    assert uses == [P1, P1]
    assert runtime.counter(P1, 1, ONCE_PER_PHASE_COUNTER) == 1
    assert runtime.state.usage_scopes[(P1, 1, ONCE_PER_PHASE_COUNTER)] == ("phase", 3)
    stages = [record for record in recorder.ordered() if isinstance(record, InvocationRecord)]
    assert [record.status for record in stages] == [
        "committed",
        "started",
        "completed",
        "committed",
        "started",
        "completed",
    ]
    assert stages[0].invocation_id != stages[3].invocation_id


def test_once_per_phase_mandatory_trigger_charges_and_expires_at_phase_boundary() -> None:
    skill = SkillId("test.phase_usage_limits.trigger")
    calls: list[int] = []

    class PhaseLimitedTrigger(General):
        id = "test.phase_usage_limits.trigger_probe"
        name = "phase-limited-trigger"
        faction = "test"
        max_health = 4

        @trigger(
            skill,
            "phase-limited trigger",
            DAMAGE_AFTER.where(lambda self, event: event.target == self.id),
            activation=TriggerActivation.MANDATORY,
            limit=OncePerPhase(),
        )
        async def watch(self: BoundPlayer, event: Damage) -> None:
            calls.append(event.amount)

    spec = PhaseLimitedTrigger.compile().skills[0].triggers[0]
    assert spec.counter == ONCE_PER_PHASE_COUNTER and spec.counter_scope == "phase"

    runtime, _rules, recorder = build_runtime(
        generals=("bystander", "phase-limited-trigger"),
        bundle=_bundle(PhaseLimitedTrigger, _Bystander),
    )
    damage = RuleContext.wrap(runtime).damage
    runtime.set_phase_context(1, P1, "play")
    assert drive(runtime, damage(P1, P2, 1)).dealt == 1
    assert calls == [1] and runtime.state.players[P2].health == 3
    assert runtime.counter(P2, 1, ONCE_PER_PHASE_COUNTER) == 1
    assert runtime.state.usage_scopes[(P2, 1, ONCE_PER_PHASE_COUNTER)] == ("phase", 1)

    # The committed mandatory trigger stays suppressed within this phase.
    assert drive(runtime, damage(P1, P2, 1)).dealt == 1
    assert calls == [1] and runtime.state.players[P2].health == 2

    runtime.set_phase_context(1, P2, "play")
    assert runtime.counter(P2, 1, ONCE_PER_PHASE_COUNTER) == 0
    assert drive(runtime, damage(P1, P2, 1)).dealt == 1
    assert calls == [1, 1] and runtime.state.players[P2].health == 1
    assert runtime.counter(P2, 1, ONCE_PER_PHASE_COUNTER) == 1
    assert runtime.state.usage_scopes[(P2, 1, ONCE_PER_PHASE_COUNTER)] == ("phase", 2)
    committed = [
        record
        for record in recorder.ordered()
        if isinstance(record, InvocationRecord)
        and record.skill == skill
        and record.status == "committed"
    ]
    assert len(committed) == 2
