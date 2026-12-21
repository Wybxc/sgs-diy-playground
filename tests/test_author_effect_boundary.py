"""Author-facing mutations must be requested through the one interpreter."""

from __future__ import annotations

from typing import Any, cast

import pytest

from sgs.contracts.ids import CapabilityGrantId, PlayerId, SkillId
from sgs.contracts.trace import InvocationRecord, StateRecord
from sgs.engine.authority import UnmediatedMutationError
from sgs.rules.authoring import DAMAGE_AFTER, BoundPlayer, Damage, General, trigger
from sgs.rules.domain import (
    CapabilityCategory,
    DisableCapabilities,
    RuleContext,
    RuleViolation,
    SkillContext,
)
from sgs.rules.sdk import ContentBundle, ContentRegistry, ExtensionPackage
from tests.helpers import build_runtime, drive

P1, P2 = PlayerId(1), PlayerId(2)


def _bundle(*classes: type[General]) -> ContentBundle:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.author-effect-boundary",
            version="1",
            generals=classes,
        ),
        digest="6" * 64,
    )
    return registry.resolve()


class Bystander(General):
    id = "test.author_effect_boundary.bystander"
    name = "boundary-bystander"
    faction = "test"
    max_health = 4


def test_author_counter_and_commit_requests_execute_only_when_awaited() -> None:
    skill = SkillId("test.author_effect_boundary.probe")
    observed: list[tuple[int, int]] = []

    class BoundaryProbe(General):
        id = "test.author_effect_boundary.probe_general"
        name = "boundary-probe"
        faction = "test"
        max_health = 4

        @trigger(
            skill,
            "boundary probe",
            DAMAGE_AFTER.where(lambda self, event: event.target == self.id),
        )
        async def watch(self: BoundPlayer, event: Damage) -> None:
            del event
            context = cast(SkillContext, self._context)
            pending_commit = self.commit_skill()
            pending_counter = self.set_counter("charge", 2)
            observed.append((self.counter("charge"), context.open))

            with pytest.raises(UnmediatedMutationError):
                context._engine.set_counter(self.id, self.instance, "charge", 99)
            with pytest.raises(UnmediatedMutationError):
                context._engine.record_invocation_decision(
                    context.invocation,
                    skill=skill,
                    owner=self.id,
                    instance=self.instance,
                    status="committed",
                )
            with pytest.raises(UnmediatedMutationError):
                context._engine.terminate("forged victory")
            assert context._engine.terminal is None

            async def hook(_moves: Any, _to: Any) -> None:
                return None

            with pytest.raises(UnmediatedMutationError):
                context._engine.add_post_move_hook(hook)
            with pytest.raises(UnmediatedMutationError):
                context.rule_effects.apply(
                    source=CapabilityGrantId("test.author_effect_boundary.direct"),
                    subject=self.id,
                    modifier=DisableCapabilities(CapabilityCategory.ARMOR),
                )
            assert context.resolutions.stack == context._resolution_ledger().stack
            assert context.resolutions.current is not None
            assert context.resolutions.current.kind == "damage"
            with pytest.raises(AttributeError):
                _ = cast(Any, context.card_uses).open_use
            with pytest.raises(AttributeError):
                _ = cast(Any, context.resolutions).open
            with pytest.raises(AttributeError):
                _ = cast(Any, context.resolutions).frame
            pending_effect = context.apply_rule_effect(
                source="test.author_effect_boundary.mediated",
                subject=self.id,
                modifier=DisableCapabilities(CapabilityCategory.ARMOR),
            )
            assert not context.capability_disabled(self.id, CapabilityCategory.ARMOR)
            with pytest.raises(RuleViolation, match="before commit"):
                await pending_effect
            assert not context.capability_disabled(self.id, CapabilityCategory.ARMOR)
            await pending_commit
            applied = await pending_effect
            assert context.capability_disabled(self.id, CapabilityCategory.ARMOR)
            await context.revoke_rule_effect(applied)
            assert not context.capability_disabled(self.id, CapabilityCategory.ARMOR)

            assert await pending_counter == 2
            with pytest.raises(RuleViolation, match="already recorded committed"):
                await self.commit_skill()
            observed.append((self.counter("charge"), context.open))

    runtime, _rules, recorder = build_runtime(
        generals=("boundary-bystander", "boundary-probe"),
        bundle=_bundle(Bystander, BoundaryProbe),
    )

    outcome = drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 1))

    assert outcome.dealt == 1
    assert runtime.state.players[P2].health == 3
    assert observed == [(0, True), (2, True)]
    stages = [
        record.status
        for record in recorder.ordered()
        if isinstance(record, InvocationRecord) and record.skill == skill
    ]
    assert stages == ["opportunity", "started", "committed", "completed"]
    counter_records = [
        record
        for record in recorder.ordered()
        if isinstance(record, StateRecord) and record.reason == "set counter charge"
    ]
    assert len(counter_records) == 1
    assert counter_records[0].invocation_id is not None
