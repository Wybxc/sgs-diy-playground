from __future__ import annotations

from typing import Any

import pytest

from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord
from sgs.rules.authoring import (
    DAMAGE_AFTER,
    BoundPlayer,
    Damage,
    General,
    RuleViolation,
    active,
    trigger,
)
from sgs.rules.domain import RuleContext, SkillContext
from sgs.rules.sdk import ONCE_PER_TURN_COUNTER, ContentBundle, ContentRegistry, ExtensionPackage
from tests.helpers import build_runtime, drive

P1 = PlayerId(1)
P2 = PlayerId(2)


def _bundle(*classes: type[General]) -> ContentBundle:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(name="test.trigger-commit", version="1", generals=classes),
        digest="e" * 64,
    )
    return registry.resolve()


def _stages(recorder: Any) -> list[InvocationRecord]:
    return [record for record in recorder.ordered() if isinstance(record, InvocationRecord)]


class _Bystander(General):
    id = "test.trigger_commit.bystander"
    name = "bystander"
    faction = "test"
    max_health = 4


def test_explicit_commit_records_once_without_a_confirm_decision() -> None:
    skill = SkillId("test.trigger_commit.direct")
    handled: list[Damage] = []

    class DirectCommit(General):
        id = "test.trigger_commit.direct_probe"
        name = "commit-probe"
        faction = "test"
        max_health = 4

        @trigger(
            skill,
            "direct commit",
            DAMAGE_AFTER.where(lambda self, event: event.target == self.id),
        )
        async def watch(self: BoundPlayer, event: Damage) -> None:
            handled.append(event)
            await self.commit_skill()
            await self.record_use(summary="显式提交", details={"amount": event.amount})

    runtime, _rules, recorder = build_runtime(
        generals=("bystander", "commit-probe"), bundle=_bundle(DirectCommit, _Bystander)
    )
    outcome = drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 1))
    assert outcome.dealt == 1 and runtime.state.players[P2].health == 3
    assert len(handled) == 1
    records = recorder.ordered()
    stages = _stages(recorder)
    assert [(r.status, r.owner, r.skill, r.instance) for r in stages] == [
        ("opportunity", P2, skill, 1),
        ("started", P2, skill, 1),
        ("committed", P2, skill, 1),
        ("completed", P2, skill, 1),
    ]
    opportunity, started, committed, completed = stages
    assert len({r.invocation_id for r in stages}) == 1
    assert opportunity.event_id == started.event_id == committed.event_id
    assert opportunity.parent == started.parent == committed.parent == completed.parent is None
    assert opportunity.seq < started.seq < committed.seq < completed.seq
    assert not [r for r in records if isinstance(r, DecisionRecord)]
    used = next(r for r in records if isinstance(r, EventRecord) and r.timing == "skill_used")
    assert used.invocation_id == committed.invocation_id
    assert committed.seq < used.seq < completed.seq
    # Explicit commit neither charges a framework counter nor fabricates a use.
    assert runtime.counter(P2, 1, ONCE_PER_TURN_COUNTER) == 0


def test_plain_confirm_inside_a_trigger_does_not_commit_or_decline() -> None:
    skill = SkillId("test.trigger_commit.confirm_only")
    answers: list[bool] = []

    class ConfirmOnly(General):
        id = "test.trigger_commit.confirm_probe"
        name = "confirm-probe"
        faction = "test"
        max_health = 4

        @trigger(skill, "ordinary confirm", DAMAGE_AFTER)
        async def watch(self: BoundPlayer, event: Damage) -> None:
            del event
            answers.append(
                await self.confirm(
                    "是否只询问是非？",
                    accept_label="是",
                    decline_label="否",
                    key="ask",
                )
            )

    runtime, _rules, recorder = build_runtime(
        generals=("bystander", "confirm-probe"), bundle=_bundle(ConfirmOnly, _Bystander)
    )
    outcome = drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 1))
    assert outcome.dealt == 1 and len(answers) == 1
    stages = _stages(recorder)
    assert [r.status for r in stages] == ["opportunity", "started", "completed"]
    decisions = [r for r in recorder.ordered() if isinstance(r, DecisionRecord)]
    assert len(decisions) == 1 and decisions[0].context == f"{skill}/ask"
    assert decisions[0].source_skill == skill
    assert decisions[0].invocation_id == stages[0].invocation_id
    assert stages[1].seq < decisions[0].seq < stages[2].seq


def test_explicit_commit_is_final_and_survives_handler_failure() -> None:
    skill = SkillId("test.trigger_commit.repeating")
    errors: list[str] = []

    class RepeatingCommit(General):
        id = "test.trigger_commit.repeating_probe"
        name = "repeating-probe"
        faction = "test"
        max_health = 4

        @trigger(skill, "commit then fail", DAMAGE_AFTER)
        async def watch(self: BoundPlayer, event: Damage) -> None:
            del event
            await self.commit_skill()
            with pytest.raises(RuleViolation, match="already recorded committed") as second:
                await self.commit_skill()
            errors.append(str(second.value))
            # invoke checks finality before asking, so no extra decision appears.
            with pytest.raises(RuleViolation, match="already recorded committed") as again:
                await self.invoke("不应再次询问", key="again")
            errors.append(str(again.value))
            raise LookupError("after explicit commitment")

    runtime, _rules, recorder = build_runtime(
        generals=("bystander", "repeating-probe"), bundle=_bundle(RepeatingCommit, _Bystander)
    )
    with pytest.raises(LookupError, match="after explicit commitment"):
        drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 1))

    # Damage was already applied; the committed handler failure records failure
    # without inventing rollback, refund, or a second commitment.
    assert runtime.state.players[P2].health == 3
    assert len(errors) == 2 and all("already recorded committed" in item for item in errors)
    assert runtime.counter(P2, 1, ONCE_PER_TURN_COUNTER) == 0
    records = recorder.ordered()
    stages = _stages(recorder)
    assert [r.status for r in stages] == ["opportunity", "started", "committed", "failed"]
    assert len({r.invocation_id for r in stages}) == 1
    assert not [r for r in records if isinstance(r, DecisionRecord)]
    after = [r for r in records if isinstance(r, EventRecord) and r.timing == "damage.after"]
    assert len(after) == 1 and after[0].status == "failed"
    assert after[0].seq < stages[2].seq  # event opened before handler stages


def test_active_handler_cannot_record_a_second_commit() -> None:
    skill = SkillId("test.trigger_commit.active")
    handled: list[bool] = []

    class ActiveProbe(General):
        id = "test.trigger_commit.active_probe"
        name = "active-probe"
        faction = "test"
        max_health = 4

        @active(skill, "active probe", offer="探针：已提交", when=lambda self: True)
        async def use(self: BoundPlayer) -> None:
            with pytest.raises(RuleViolation, match="already recorded committed"):
                await self.commit_skill()
            handled.append(True)

    runtime, rules, recorder = build_runtime(
        generals=("active-probe", "bystander"), bundle=_bundle(ActiveProbe, _Bystander)
    )
    requests = rules.active_requests(runtime, runtime.state, P1)
    assert len(requests) == 1
    instance, definition, request = requests[0]
    assert definition.active is not None
    drive(runtime, definition.active.execute(runtime, P1, instance, request))
    assert handled == [True]
    stages = _stages(recorder)
    assert [(r.status, r.owner, r.skill) for r in stages] == [
        ("committed", P1, skill),
        ("started", P1, skill),
        ("completed", P1, skill),
    ]
    assert len({r.invocation_id for r in stages}) == 1


def test_commit_rejects_a_grant_revoked_during_its_own_handler() -> None:
    skill = SkillId("test.trigger_commit.revoked")
    contexts: list[SkillContext] = []
    rejected: list[str] = []

    class RevokedCommit(General):
        id = "test.trigger_commit.revoked_probe"
        name = "revoked-probe"
        faction = "test"
        max_health = 4

        @trigger(skill, "grant removed before commit", DAMAGE_AFTER)
        async def watch(self: BoundPlayer, event: Damage) -> None:
            del event
            context = self._context
            assert isinstance(context, SkillContext)
            contexts.append(context)
            await context._engine.revoke_skill_effect(
                self.id, self.instance, reason="test: revoke during trigger"
            )
            with pytest.raises(RuleViolation, match="no longer active") as error:
                await self.commit_skill()
            rejected.append(str(error.value))

    runtime, _rules, recorder = build_runtime(
        generals=("bystander", "revoked-probe"), bundle=_bundle(RevokedCommit, _Bystander)
    )
    outcome = drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 1))
    assert outcome.dealt == 1 and runtime.state.players[P2].health == 3
    assert len(rejected) == 1 and "grant instance 1 is no longer active" in rejected[0]
    assert runtime.state.grant_of(P2, 1) is None
    assert len(contexts) == 1 and not contexts[0].open
    with pytest.raises(RuleViolation, match="has ended"):
        contexts[0].commit_skill()
    stages = _stages(recorder)
    assert [r.status for r in stages] == ["opportunity", "started", "completed"]
    assert [r.invocation_id for r in stages] == [stages[0].invocation_id] * 3
