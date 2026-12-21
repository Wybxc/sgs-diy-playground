from __future__ import annotations

from dataclasses import FrozenInstanceError
from typing import Any, cast

import pytest

from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import EventRecord, InvocationRecord, StateRecord
from sgs.rules.authoring import (
    BoundAction,
    BoundPlayer,
    InvocationClosedError,
    PlayerRef,
    RecoverHealth,
    RecoveryOutcome,
    RuleViolation,
)
from sgs.rules.domain import RuleContext, SkillContext
from sgs.rules.domain.actions import Action
from sgs.rules.fixture.constants import WUSHENG
from tests.helpers import build_runtime, drive

P1 = PlayerId(1)
P2 = PlayerId(2)


def test_pure_recovery_action_caps_actual_healing_and_records_public_outcome() -> None:
    runtime, _rules, recorder = build_runtime()
    runtime.change_health(P2, -2, reason="test: injured")
    action = RecoverHealth(target=P2, amount=3, reason="探针回复", actor=P1)
    same = RecoverHealth(target=P2, amount=3, reason="探针回复", actor=P1)
    assert action == same and hash(action) == hash(same) and isinstance(action, Action)
    field = "amount"
    with pytest.raises(FrozenInstanceError):
        setattr(action, field, 9)

    ctx = RuleContext.wrap(runtime)
    assert action.available(ctx)
    bound = action.bind(ctx)
    assert isinstance(bound, BoundAction) and bound.context is ctx
    assert bound.describe().to_dict() == {
        "kind": "recover_health",
        "parameters": {"target": 2, "amount": 3, "source_skill": None},
    }
    assert runtime.state.players[P2].health == 2
    outcome = drive(runtime, bound)
    assert isinstance(outcome, RecoveryOutcome)
    assert (outcome.target, outcome.requested) == (P2, 3)
    assert (outcome.health_before, outcome.health_after, outcome.recovered) == (2, 4, 2)
    assert runtime.state.players[P2].health == 4
    healed = next(
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == "healed"
    )
    assert healed.actor == P1 and healed.targets == (P2,)
    assert healed.payload == {"target": 2, "before": 2, "after": 4, "requested": 3, "recovered": 2}
    assert not action.available(ctx)
    with pytest.raises(RuleViolation, match="already at full health"):
        drive(runtime, bound.execute())
    assert runtime.state.players[P2].health == 4


def test_bound_player_recovery_is_attributed_and_expires_with_invocation() -> None:
    runtime, _rules, recorder = build_runtime()
    runtime.change_health(P2, -3, reason="test: injured")
    skill = SkillId(WUSHENG)
    instance = runtime.state.players[P1].skills[0].instance
    captured: list[Any] = []

    async def program() -> RecoveryOutcome:
        async with runtime.invocation(skill=skill, owner=P1, instance=instance) as scope:
            ctx = SkillContext(
                RuleContext.wrap(runtime),
                owner=P1,
                skill=skill,
                instance=instance,
                invocation=scope.id,
            )
            await ctx.commit_skill()
            actor = BoundPlayer(PlayerRef(P1), ctx)
            action = actor.recover(actor.player(P2), 2, message="探针：回复体力")
            captured.extend((actor, action))
            assert isinstance(action, BoundAction) and isinstance(action.action, RecoverHealth)
            assert action.action.source_skill is None
            assert action.describe().to_dict() == {
                "kind": "recover_health",
                "parameters": {"target": 2, "amount": 2, "source_skill": str(skill)},
            }
            return await action

    outcome = drive(runtime, program())
    assert outcome == RecoveryOutcome(P2, 2, 1, 3, 2)
    assert runtime.state.players[P2].health == 3
    invocation = next(record for record in recorder.records if isinstance(record, InvocationRecord))
    assert (invocation.status, invocation.skill, invocation.owner) == ("started", skill, P1)
    healed = next(
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == "healed"
    )
    assert (
        healed.source_skill == skill
        and healed.actor == P1
        and healed.invocation_id == invocation.invocation_id
    )
    changed = next(
        record
        for record in recorder.records
        if isinstance(record, StateRecord) and record.invocation_id == invocation.invocation_id
    )
    assert changed.reason == "探针：回复体力"

    # The closed skill context cannot revive or reuse its bound healing intent.
    actor, action = captured
    with pytest.raises(InvocationClosedError, match="has ended"):
        actor.recover(actor.player(P2), 1)
    with pytest.raises(InvocationClosedError, match="has ended"):
        drive(runtime, action.execute())
    assert runtime.state.players[P2].health == 3


def test_recovery_rejects_invalid_amounts_dead_and_unknown_targets_without_mutation() -> None:
    runtime, _rules, recorder = build_runtime()
    ctx = RuleContext.wrap(runtime)
    for reason in ("", "   "):
        with pytest.raises(ValueError, match="non-empty visible reason"):
            RecoverHealth(target=P2, amount=1, reason=reason)
    snapshot = runtime.state.snapshot()
    for amount in (0, -1, True, 1.5):
        invalid = RecoverHealth(target=P2, amount=cast(Any, amount), reason="probe")
        assert not invalid.available(ctx)
        with pytest.raises(RuleViolation, match="positive integer"):
            drive(runtime, invalid.execute(ctx))
    unknown = RecoverHealth(target=PlayerId(99), amount=1, reason="probe")
    assert not unknown.available(ctx)
    runtime.change_health(P2, -1, reason="test: injured")
    runtime.set_alive(P2, False, reason="test: dead")
    dead = RecoverHealth(target=P2, amount=1, reason="probe")
    assert not dead.available(ctx)
    with pytest.raises(RuleViolation, match="dead player"):
        drive(runtime, dead.execute(ctx))
    assert runtime.state.players[P2].health == 3 and not runtime.state.players[P2].alive
    assert not [record for record in recorder.records if isinstance(record, EventRecord)]
    # Only our fixture setup mutations were recorded; no recovery state was written.
    assert snapshot != runtime.state.snapshot()


def test_recovery_action_can_be_offered_through_bound_context_factory() -> None:
    runtime, _rules, _recorder = build_runtime()
    runtime.change_health(P2, -1, reason="test: injured")
    ctx = RuleContext.wrap(runtime)
    action: Any = ctx.recover_health(P2, 1, reason="探针选择项")
    assert isinstance(action, BoundAction) and action.context is ctx
    assert action.action == RecoverHealth(target=P2, amount=1, reason="探针选择项")
    assert action.describe().to_dict()["parameters"]["source_skill"] is None
    outcome = drive(runtime, action)
    assert outcome.recovered == 1 and runtime.state.players[P2].health == 4
