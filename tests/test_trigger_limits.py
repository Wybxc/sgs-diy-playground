from __future__ import annotations

from typing import Any, cast

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, InvocationRecord, StateRecord
from sgs.rules.authoring import (
    DAMAGE_AFTER,
    BoundPlayer,
    Damage,
    General,
    OncePerTurn,
    active,
    trigger,
)
from sgs.rules.domain import RuleContext
from sgs.rules.fixture.rules import reset_turn_state
from sgs.rules.sdk import (
    ONCE_PER_TURN_COUNTER,
    ContentBundle,
    ContentError,
    ContentRegistry,
    ExtensionPackage,
)
from sgs.strategy.policies import DemoPolicy
from tests.helpers import ScriptedPolicy, build_runtime, drive

P1 = PlayerId(1)
P2 = PlayerId(2)


def _bundle(*classes: type[General]) -> ContentBundle:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(name="test.trigger-limits", version="1", generals=classes),
        digest="f" * 64,
    )
    return registry.resolve()


def _stages(recorder: Any) -> list[InvocationRecord]:
    return [record for record in recorder.ordered() if isinstance(record, InvocationRecord)]


def _charges(recorder: Any, invocation_id: Any = None) -> list[StateRecord]:
    return [
        record
        for record in recorder.ordered()
        if isinstance(record, StateRecord)
        and record.reason == f"set counter {ONCE_PER_TURN_COUNTER}"
        and (invocation_id is None or record.invocation_id == invocation_id)
    ]


class _Bystander(General):
    id = "test.trigger_limits.bystander"
    name = "bystander"
    faction = "test"
    max_health = 4


def test_limited_trigger_commit_charges_once_then_suppresses_until_turn_reset() -> None:
    skill = SkillId("test.trigger_limits.commit")
    calls: list[int] = []

    class LimitedCommit(General):
        id = "test.trigger_limits.commit_probe"
        name = "limited-commit"
        faction = "test"
        max_health = 4

        @trigger(
            skill,
            "limited direct commit",
            DAMAGE_AFTER.where(lambda self, event: event.target == self.id),
            limit=OncePerTurn(),
        )
        async def watch(self: BoundPlayer, event: Damage) -> None:
            await self.commit_skill()
            calls.append(event.amount)

    runtime, rules, recorder = build_runtime(
        generals=("bystander", "limited-commit"), bundle=_bundle(LimitedCommit, _Bystander)
    )
    damage = RuleContext.wrap(runtime).damage
    assert drive(runtime, damage(P1, P2, 1)).dealt == 1
    assert runtime.state.players[P2].health == 3
    assert runtime.counter(P2, 1, ONCE_PER_TURN_COUNTER) == 1
    assert calls == [1]
    first = _stages(recorder)
    assert [(r.status, r.owner, r.skill) for r in first] == [
        ("opportunity", P2, skill),
        ("started", P2, skill),
        ("committed", P2, skill),
        ("completed", P2, skill),
    ]
    assert len({r.invocation_id for r in first}) == 1
    started, committed, completed = first[1], first[2], first[3]
    charges = _charges(recorder)
    assert len(charges) == 1
    assert charges[0].invocation_id == committed.invocation_id
    assert started.seq < charges[0].seq < committed.seq < completed.seq
    assert not [r for r in recorder.ordered() if isinstance(r, DecisionRecord)]

    # The next occurrence settles without recording another opportunity/handler.
    assert drive(runtime, damage(P1, P2, 1)).dealt == 1
    assert runtime.state.players[P2].health == 2
    assert calls == [1] and _stages(recorder) == first
    assert runtime.counter(P2, 1, ONCE_PER_TURN_COUNTER) == 1

    # Reset belongs to the fixture turn loop; the declaration then allows a new
    # opportunity and a fresh committed use under a new invocation id.
    reset_turn_state(runtime, rules, P2)
    assert runtime.counter(P2, 1, ONCE_PER_TURN_COUNTER) == 0
    assert drive(runtime, damage(P1, P2, 1)).dealt == 1
    assert runtime.state.players[P2].health == 1
    assert calls == [1, 1]
    stages = _stages(recorder)
    second = stages[len(first) :]
    assert [r.status for r in second] == ["opportunity", "started", "committed", "completed"]
    assert second[0].invocation_id != first[0].invocation_id
    assert len({r.invocation_id for r in second}) == 1
    charge_after_reset = _charges(recorder, second[2].invocation_id)
    assert len(charge_after_reset) == 1
    assert second[1].seq < charge_after_reset[0].seq < second[2].seq
    assert runtime.counter(P2, 1, ONCE_PER_TURN_COUNTER) == 1


def test_limited_trigger_invoke_decline_does_not_charge_and_can_ask_again() -> None:
    skill = SkillId("test.trigger_limits.invoke")
    answers = iter((False, True))
    decisions_seen: list[bool] = []
    applied: list[int] = []

    def choose(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        del observation
        assert request.context.reason == f"{skill}/activate"
        assert [option.label for option in view.options] == ["发动", "不发动"]
        answer = next(answers)
        decisions_seen.append(answer)
        return pick(view.options[0 if answer else 1].handle)

    class LimitedInvoke(General):
        id = "test.trigger_limits.invoke_probe"
        name = "limited-invoke"
        faction = "test"
        max_health = 4

        @trigger(skill, "limited invoke", DAMAGE_AFTER, limit=OncePerTurn())
        async def watch(self: BoundPlayer, event: Damage) -> None:
            accepted = await self.invoke(
                "是否发动限一次技能？",
                accept_label="发动",
                decline_label="不发动",
                key="activate",
            )
            if accepted:
                applied.append(event.amount)

    runtime, _rules, recorder = build_runtime(
        generals=("bystander", "limited-invoke"),
        bundle=_bundle(LimitedInvoke, _Bystander),
        policies={P1: DemoPolicy(1), P2: ScriptedPolicy(choose)},
    )
    damage = RuleContext.wrap(runtime).damage
    assert drive(runtime, damage(P1, P2, 1)).dealt == 1
    assert runtime.state.players[P2].health == 3
    assert decisions_seen == [False] and applied == []
    assert runtime.counter(P2, 1, ONCE_PER_TURN_COUNTER) == 0
    declined = _stages(recorder)
    assert [r.status for r in declined] == ["opportunity", "started", "declined", "completed"]
    declined_decision = next(r for r in recorder.ordered() if isinstance(r, DecisionRecord))
    assert declined_decision.invocation_id == declined[0].invocation_id
    assert declined[1].seq < declined_decision.seq < declined[2].seq < declined[3].seq
    assert _charges(recorder) == []

    # Declining did not consume the declaration, so the next damage asks again.
    assert drive(runtime, damage(P1, P2, 1)).dealt == 1
    assert runtime.state.players[P2].health == 2
    assert decisions_seen == [False, True] and applied == [1]
    stages = _stages(recorder)
    accepted = stages[len(declined) :]
    assert [r.status for r in accepted] == ["opportunity", "started", "committed", "completed"]
    assert accepted[0].invocation_id != declined[0].invocation_id
    assert runtime.counter(P2, 1, ONCE_PER_TURN_COUNTER) == 1
    decisions = [r for r in recorder.ordered() if isinstance(r, DecisionRecord)]
    accepted_decision = decisions[1]
    charge = _charges(recorder, accepted[2].invocation_id)
    assert len(charge) == 1 and len(decisions) == 2
    assert charge[0].invocation_id == accepted[2].invocation_id
    assert accepted[1].seq < accepted_decision.seq < charge[0].seq < accepted[2].seq
    assert accepted[0].event_id == accepted[1].event_id == accepted[2].event_id
    assert accepted[2].seq < accepted[3].seq

    # The accepted commit now blocks another opportunity in this turn.
    assert drive(runtime, damage(P1, P2, 1)).dealt == 1
    assert runtime.state.players[P2].health == 1
    assert len(decisions_seen) == 2 and applied == [1]
    assert _stages(recorder) == stages
    assert runtime.counter(P2, 1, ONCE_PER_TURN_COUNTER) == 1


def test_limited_trigger_failure_after_invoke_commit_keeps_charge_and_blocks_reentry() -> None:
    skill = SkillId("test.trigger_limits.failure")
    seen: list[bool] = []

    def accept(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        del observation, request
        return pick(view.options[0].handle)

    class LimitedFailure(General):
        id = "test.trigger_limits.failure_probe"
        name = "limited-failure"
        faction = "test"
        max_health = 4

        @trigger(skill, "limited failure", DAMAGE_AFTER, limit=OncePerTurn())
        async def watch(self: BoundPlayer, event: Damage) -> None:
            del event
            accepted = await self.invoke(
                "是否发动随后失败的技能？",
                accept_label="发动",
                decline_label="不发动",
                key="activate",
            )
            seen.append(accepted)
            raise LookupError("after limited commit")

    runtime, _rules, recorder = build_runtime(
        generals=("bystander", "limited-failure"),
        bundle=_bundle(LimitedFailure, _Bystander),
        policies={P1: DemoPolicy(1), P2: ScriptedPolicy(accept)},
    )
    damage = RuleContext.wrap(runtime).damage
    with pytest.raises(LookupError, match="after limited commit"):
        drive(runtime, damage(P1, P2, 1))
    assert runtime.state.players[P2].health == 3
    assert seen == [True]
    assert runtime.counter(P2, 1, ONCE_PER_TURN_COUNTER) == 1
    stages = _stages(recorder)
    assert [r.status for r in stages] == ["opportunity", "started", "committed", "failed"]
    assert len({r.invocation_id for r in stages}) == 1
    charge = _charges(recorder, stages[2].invocation_id)
    assert len(charge) == 1 and stages[1].seq < charge[0].seq < stages[2].seq < stages[3].seq
    decisions = [r for r in recorder.ordered() if isinstance(r, DecisionRecord)]
    assert len(decisions) == 1 and decisions[0].invocation_id == stages[0].invocation_id
    assert decisions[0].seq < charge[0].seq

    # The exception was fully unwound; later damage still resolves, but the
    # failed committed use is not refunded or offered again this turn.
    assert drive(runtime, damage(P1, P2, 1)).dealt == 1
    assert runtime.state.players[P2].health == 2
    assert seen == [True] and _stages(recorder) == stages
    assert runtime.counter(P2, 1, ONCE_PER_TURN_COUNTER) == 1


def test_limited_declaration_does_not_charge_without_an_explicit_decision() -> None:
    skill = SkillId("test.trigger_limits.observing")
    observed: list[int] = []

    class ObservingOnly(General):
        id = "test.trigger_limits.observing_probe"
        name = "observing-only"
        faction = "test"
        max_health = 4

        @trigger(skill, "observe only", DAMAGE_AFTER, limit=OncePerTurn())
        async def watch(self: BoundPlayer, event: Damage) -> None:
            del self
            observed.append(event.amount)

    runtime, _rules, recorder = build_runtime(
        generals=("bystander", "observing-only"),
        bundle=_bundle(ObservingOnly, _Bystander),
    )
    damage = RuleContext.wrap(runtime).damage
    assert drive(runtime, damage(P1, P2, 1)).dealt == 1
    assert drive(runtime, damage(P1, P2, 1)).dealt == 1
    assert observed == [1, 1]
    # Entering, observing and returning are not a declared activation. Without
    # invoke/commit_skill there is no committed use to charge or suppress.
    assert runtime.counter(P2, 1, ONCE_PER_TURN_COUNTER) == 0
    stages = _stages(recorder)
    assert [r.status for r in stages] == [
        "opportunity",
        "started",
        "completed",
        "opportunity",
        "started",
        "completed",
    ]
    assert len({r.invocation_id for r in stages}) == 2
    assert _charges(recorder) == []


def test_new_turn_expires_trigger_usage_for_every_player_without_fixture_reset() -> None:
    skill = SkillId("test.trigger_limits.other_turn")
    used: list[int] = []

    class LimitedOwner(General):
        id = "test.trigger_limits.other_turn_probe"
        name = "limited-owner"
        faction = "test"
        max_health = 4

        @trigger(skill, "limited owner", DAMAGE_AFTER, limit=OncePerTurn())
        async def watch(self: BoundPlayer, event: Damage) -> None:
            await self.commit_skill()
            used.append(event.amount)

    runtime, _rules, recorder = build_runtime(
        generals=("bystander", "limited-owner"), bundle=_bundle(LimitedOwner, _Bystander)
    )
    damage = RuleContext.wrap(runtime).damage
    # P2 owns and commits the skill during P2's turn, not during P1's turn.
    runtime.set_phase_context(1, P2, "play")
    assert drive(runtime, damage(P1, P2, 1)).dealt == 1
    assert used == [1] and runtime.counter(P2, 1, ONCE_PER_TURN_COUNTER) == 1
    assert runtime.state.usage_scopes[(P2, 1, ONCE_PER_TURN_COUNTER)] == ("turn", 1)
    first = _stages(recorder)

    assert drive(runtime, damage(P1, P2, 1)).dealt == 1
    assert used == [1] and _stages(recorder) == first

    # P1's next turn is a new turn instance. The engine expires P2's counter
    # even though reset_turn_state(P1) is never invoked and P1 is not the owner.
    runtime.set_phase_context(2, P1, "play")
    assert runtime.state.current_player == P1 and runtime.state.turn_number == 2
    assert runtime.counter(P2, 1, ONCE_PER_TURN_COUNTER) == 0
    assert runtime.state.usage_scopes == {}
    expired = [
        record
        for record in recorder.ordered()
        if isinstance(record, StateRecord)
        and record.reason == f"set counter {ONCE_PER_TURN_COUNTER}"
        and record.invocation_id is None
    ]
    assert len(expired) == 1

    runtime.change_health(P2, 2, reason="test: restore health for next turn")
    assert drive(runtime, damage(P1, P2, 1)).dealt == 1
    assert used == [1, 1]
    stages = _stages(recorder)
    second = stages[len(first) :]
    assert [r.status for r in second] == ["opportunity", "started", "committed", "completed"]
    assert second[0].invocation_id != first[0].invocation_id
    assert runtime.counter(P2, 1, ONCE_PER_TURN_COUNTER) == 1
    assert runtime.state.usage_scopes[(P2, 1, ONCE_PER_TURN_COUNTER)] == ("turn", 2)
    charge = _charges(recorder, second[2].invocation_id)
    assert len(charge) == 1 and second[1].seq < charge[0].seq < second[2].seq


def test_new_turn_expires_once_per_turn_active_without_manual_reset() -> None:
    skill = SkillId("test.trigger_limits.active_scope")
    uses: list[PlayerId] = []

    class LimitedActive(General):
        id = "test.trigger_limits.active_scope_probe"
        name = "limited-active"
        faction = "test"
        max_health = 4

        @active(
            skill,
            "limited active",
            offer="探针：限一次",
            when=lambda self: True,
            limit=OncePerTurn(),
        )
        async def use(self: BoundPlayer) -> None:
            uses.append(self.id)

    runtime, rules, recorder = build_runtime(
        generals=("limited-active", "bystander"), bundle=_bundle(LimitedActive, _Bystander)
    )
    runtime.set_phase_context(1, P1, "play")

    def activate() -> None:
        requests = rules.active_requests(runtime, runtime.state, P1)
        assert len(requests) == 1
        instance, definition, request = requests[0]
        assert definition.active is not None
        drive(runtime, definition.active.execute(runtime, P1, instance, request))

    activate()
    assert uses == [P1] and runtime.counter(P1, 1, ONCE_PER_TURN_COUNTER) == 1
    assert rules.active_requests(runtime, runtime.state, P1) == ()
    assert runtime.state.usage_scopes[(P1, 1, ONCE_PER_TURN_COUNTER)] == ("turn", 1)
    first = _stages(recorder)
    assert [r.status for r in first] == ["committed", "started", "completed"]

    # Another phase within the same turn id keeps the per-turn usage.
    runtime.set_phase_context(1, P2, "discard")
    assert runtime.counter(P1, 1, ONCE_PER_TURN_COUNTER) == 1
    assert rules.active_requests(runtime, runtime.state, P1) == ()
    assert _stages(recorder) == first

    runtime.set_phase_context(2, P2, "draw")
    assert runtime.counter(P1, 1, ONCE_PER_TURN_COUNTER) == 0
    assert runtime.state.usage_scopes == {}
    activate()
    assert uses == [P1, P1]
    stages = _stages(recorder)
    second = stages[len(first) :]
    assert [r.status for r in second] == ["committed", "started", "completed"]
    assert second[0].invocation_id != first[0].invocation_id
    assert runtime.counter(P1, 1, ONCE_PER_TURN_COUNTER) == 1
    assert runtime.state.usage_scopes[(P1, 1, ONCE_PER_TURN_COUNTER)] == ("turn", 2)


def test_trigger_limit_declaration_is_validated_and_frozen_in_compiled_spec() -> None:
    with pytest.raises(
        ContentError, match="limit must be OncePerTurn, OncePerPhase, or OncePerGame"
    ):
        trigger(
            SkillId("test.trigger_limits.bad"),
            "bad limit",
            DAMAGE_AFTER,
            limit=cast(Any, True),
        )
    skill = SkillId("test.trigger_limits.compiled")
    limited = OncePerTurn()

    class CompiledLimit(General):
        id = "test.trigger_limits.compiled_probe"
        name = "compiled-limit"
        faction = "test"
        max_health = 4

        @trigger(skill, "compiled limit", DAMAGE_AFTER, priority=5, limit=limited)
        async def watch(self: BoundPlayer, event: Damage) -> None:
            del self, event

    spec = CompiledLimit.compile().skills[0].triggers[0]
    assert spec.timing == DAMAGE_AFTER.timing and spec.priority == 5
    assert spec.counter == ONCE_PER_TURN_COUNTER
    assert spec.pattern is DAMAGE_AFTER
    with pytest.raises(AttributeError):
        cast(Any, spec).counter = None
