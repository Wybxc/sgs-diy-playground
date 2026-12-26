"""Interrupted phase, completed application and phase skips through the real loop.

sn=112 §二.2 separates continuing/committed effects from the source grant.
sn=118 O completes the current window (including nested work) before jumping
to turn-before-end 1. A skipped phase has no start/end windows (sn=113).
The probes below declare their own durations, never an extra game trigger.
"""

from __future__ import annotations

from typing import Any

import pytest

from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import EventRecord, RuleEffectRecord
from sgs.engine.runtime import DRAW_EVENT
from sgs.engine.scheduler import TurnScheduler
from sgs.rules.authoring import (
    PHASE_BEFORE_START,
    TURN_BEFORE_END,
    TURN_END,
    AfterDamageRecovery,
    BoundPlayer,
    General,
    Skill,
)
from sgs.rules.domain import (
    DRAW_PHASE_BODY_EVENT,
    DRAW_PHASE_START_SECOND_EVENT,
    RuleEffectUntil,
)
from sgs.rules.sdk import ModifierOp, ModifierSpec, RuleBook
from sgs.rules.standard_military.loop import (
    PHASE_END_EVENT,
    PHASE_SKIPPED_EVENT,
    PHASE_START_EVENT,
    run_game,
)
from tests.helpers import drive
from tests.test_standard_military_basic_rules import _runtime
from tests.test_trigger_limits import _bundle

A, B, C = PlayerId(1), PlayerId(2), PlayerId(3)
SOURCE = SkillId("probe.lifetime/lend")
TEMP = SkillId("probe.lifetime/lent")
SKIP = SkillId("probe.lifetime/skip")
WATCH = SkillId("probe.lifetime/watch")


@pytest.mark.parametrize(
    "timing",
    [
        PHASE_START_EVENT,
        DRAW_PHASE_START_SECOND_EVENT,
        DRAW_PHASE_BODY_EVENT,
        DRAW_EVENT,
        PHASE_END_EVENT,
        PHASE_SKIPPED_EVENT,
    ],
)
def test_interrupted_phase_closes_scopes_after_pending_work_without_fake_windows(
    timing: str,
) -> None:
    inside: list[tuple[bool, int, bool, int]] = []
    before_end: list[tuple[int, int, bool]] = []
    skipped = timing == PHASE_SKIPPED_EVENT

    class Host(General):
        id = "test.lifetime"
        name = "寄灯"
        faction = "test"
        max_health = 4
        lend = Skill("寄灯", id=SOURCE)
        lent = Skill("灯", id=TEMP)
        skip = Skill("越过", id=SKIP)
        watch = Skill("观测", id=WATCH)

        @lent.trigger(TURN_BEFORE_END)
        async def expired(self: BoundPlayer, event: Any) -> None:
            raise AssertionError("a closed phase lent a skill into turn end")

        @skip.trigger(PHASE_BEFORE_START.where(lambda owner, event: event.actor == owner.id))
        async def skip_phase(self: BoundPlayer, event: Any) -> None:
            await self.commit_skill()
            await self.skip_current_phase(message="skip the first draw phase")

        @lend.trigger(timing)
        async def apply_and_depart(self: BoundPlayer, event: Any) -> None:
            if event.actor != self.id:
                return
            await self.commit_skill()
            target = self.player(B)
            if not skipped:
                phase_end = RuleEffectUntil(PHASE_END_EVENT, subject=A)
                await target.apply_rule_effect(
                    ModifierSpec("draw_count", 0, 0, ModifierOp.ADD, 1, "phase"),
                    until=phase_end,
                )
                await target.grant_skill(TEMP, until=phase_end)
            await target.apply_rule_effect(
                ModifierSpec("draw_count", 0, 0, ModifierOp.ADD, 2, "turn"),
                until=RuleEffectUntil(TURN_BEFORE_END.timing, subject=A),
            )
            await target.apply_rule_effect(
                AfterDamageRecovery(one_shot=True, reason="one unspent light"),
                until=RuleEffectUntil(TURN_END.timing, subject=A),
            )
            await self.damage(self, 4)
            # The rest of the committed invocation still runs in this window.
            for _ in range(2):
                await self.damage(target, 1)
                inside.append((self.alive, target.draw_count, target.has_skill(TEMP), target.hp))

        @watch.trigger(TURN_BEFORE_END.where(lambda owner, event: event.actor == A))
        async def inspect(self: BoundPlayer, event: Any) -> None:
            before_end.append((event.payload["slot"], self.draw_count, self.has_skill(TEMP)))

    runtime, rules, recorder, _ = _runtime({}, seats=(1, 2, 3), triggers=RuleBook(_bundle(Host)))
    runtime.scheduler = TurnScheduler(
        ("draw", "end"), (A, B, C), lambda player: runtime.state.players[player].alive
    )
    runtime.grant_skill(A, SOURCE)
    if skipped:
        runtime.grant_skill(A, SKIP)
    runtime.grant_skill(B, WATCH)
    result = drive(runtime, run_game(runtime, max_phases=1 if skipped else 2))

    assert result.stop_reason == "max_phases"
    assert not runtime.player(A).alive and runtime.player(B).alive
    assert inside == [(False, 4 if skipped else 5, not skipped, hp) for hp in (4, 3)]
    assert before_end == [(i, 4 if i < 7 else 2, False) for i in range(1, 8)]
    events = [item for item in recorder.records if isinstance(item, EventRecord)]
    assert [item.source_skill for item in events if item.timing == "healed"] == [SOURCE]
    windows = [item.timing for item in events if item.actor == A]
    assert windows.count(PHASE_START_EVENT) == int(not skipped)
    assert windows.count(PHASE_END_EVENT) == int(timing == PHASE_END_EVENT)
    assert windows.count(PHASE_SKIPPED_EVENT) == int(skipped)
    assert windows.count(TURN_END.timing) == 1
    [turn_end] = [item for item in events if item.actor == A and item.timing == TURN_END.timing]
    assert turn_end.payload["ended_early"] is True
    assert any(item.actor == B and item.timing == PHASE_START_EVENT for item in events)
    effects = [item for item in recorder.records if isinstance(item, RuleEffectRecord)]
    applied = [item for item in effects if item.action == "applied"]
    assert len(applied) == (2 if skipped else 4)
    for effect in applied:
        assert effect.subject == B and effect.source.startswith(f"skill:{SOURCE}#instance:")
        [closed] = [
            item
            for item in effects
            if item.action == "revoked" and item.rule_effect_id == effect.rule_effect_id
        ]
        assert effect.seq < closed.seq < turn_end.seq
    assert rules.context.rule_effects.active == ()
    assert runtime.state.invariant_violations() == []


def test_skip_does_not_expire_future_phase_or_unrelated_subject() -> None:
    at_end: list[tuple[PlayerId, int]] = []

    class Host(General):
        id = "test.lifetime.skip"
        name = "延期"
        faction = "test"
        max_health = 4
        skip = Skill("越过", id=SKIP)
        watch = Skill("观测", id=WATCH)

        @skip.trigger(
            PHASE_BEFORE_START.where(
                lambda owner, event: event.actor == owner.id and event.payload["phase"] == "draw"
            )
        )
        async def skip_draw(self: BoundPlayer, event: Any) -> None:
            await self.commit_skill()
            for actor, amount in ((A, 1), (B, 2)):
                await self.player(C).apply_rule_effect(
                    ModifierSpec("draw_count", 0, 0, ModifierOp.ADD, amount, "until actual end"),
                    until=RuleEffectUntil(PHASE_END_EVENT, subject=actor),
                )
            await self.skip_current_phase(message="skip first draw")

        @watch.trigger(PHASE_END_EVENT)
        async def inspect(self: BoundPlayer, event: Any) -> None:
            at_end.append((event.actor, self.draw_count))

    runtime, rules, _, _ = _runtime({}, seats=(1, 2, 3), triggers=RuleBook(_bundle(Host)))
    runtime.scheduler = TurnScheduler(
        ("draw", "end"), (A, B, C), lambda player: runtime.state.players[player].alive
    )
    runtime.grant_skill(A, SKIP)
    runtime.grant_skill(C, WATCH)
    result = drive(runtime, run_game(runtime, max_phases=2))

    assert result.stop_reason == "max_phases"
    assert at_end == [(A, 5), (B, 4)]
    assert rules.context.queries.draw_count(C) == 2
    assert rules.context.rule_effects.active == ()
    assert runtime.state.invariant_violations() == []


def test_one_shot_batch_belongs_to_the_same_damage_when_healing_causes_nested_damage() -> None:
    """Both independent effects match 1 damage. Neither belongs to the nested 2."""

    triggered: list[int] = []

    class Host(General):
        id = "test.lifetime.reentry"
        name = "对烛"
        faction = "test"
        max_health = 4
        lend = Skill("寄灯", id=SOURCE)
        watch = Skill("回响", id=WATCH)

        @lend.trigger("probe.apply")
        async def apply(self: BoundPlayer, event: Any) -> None:
            await self.commit_skill()
            await self.player(B).apply_rule_effect(
                AfterDamageRecovery(one_shot=True, reason="one light"),
                until=RuleEffectUntil(TURN_END.timing, subject=A),
            )

        @watch.trigger("healed")
        async def nest(self: BoundPlayer, event: Any) -> None:
            await self.commit_skill()
            triggered.append(self.hp)
            if len(triggered) == 1:
                await self.damage(self, 2)

    runtime, rules, recorder, _ = _runtime({}, seats=(1, 2, 3), triggers=RuleBook(_bundle(Host)))
    runtime.set_phase_context(1, A, "play")
    lost = runtime.grant_skill(A, SOURCE)
    runtime.grant_skill(C, SOURCE)
    runtime.grant_skill(B, WATCH)
    drive(runtime, runtime.dispatch("probe.apply", actor=A, targets=(B,), summary="two lights"))
    drive(runtime, runtime.revoke_skill_effect(A, lost, reason="lose source"))
    drive(runtime, rules.context.resolve_damage(A, C, 4))
    assert not runtime.player(C).alive
    assert len(rules.context.rule_effects.active) == 2
    drive(runtime, rules.context.resolve_damage(A, B, 1))
    assert triggered == [4, 3]
    assert rules.context.rule_effects.active == ()
    drive(runtime, rules.context.resolve_damage(A, B, 1))
    assert runtime.player(B).health == 2
    effects = [item for item in recorder.records if isinstance(item, RuleEffectRecord)]
    [first, second, spent_first, spent_second] = effects
    assert first.source != second.source
    assert first.rule_effect_id != second.rule_effect_id
    assert [r.action for r in effects] == ["applied", "applied", "revoked", "revoked"]
    assert spent_first.rule_effect_id == first.rule_effect_id
    assert spent_second.rule_effect_id == second.rule_effect_id
    heals = [
        item
        for item in recorder.records
        if isinstance(item, EventRecord) and item.timing == "healed"
    ]
    assert [(h.source_skill, h.payload["recovered"]) for h in heals] == [(SOURCE, 1), (SOURCE, 1)]
    assert [h.actor for h in heals] == [A, C]
    assert [h.payload["source_rule_effect"] for h in heals] == [
        first.rule_effect_id,
        second.rule_effect_id,
    ]
    assert spent_second.seq < heals[0].seq
    assert runtime.state.invariant_violations() == []


@pytest.mark.parametrize("withdraw", [False, True])
def test_reusable_effect_is_rechecked_if_first_healing_revokes_it(withdraw: bool) -> None:
    from sgs.rules.domain.ruleeffects import RuleEffect

    handles: list[RuleEffect] = []
    applied: list[int] = []

    class Host(General):
        id = "test.lifetime.withdraw"
        name = "续灯"
        faction = "test"
        max_health = 4
        watch = Skill("续灯", id=WATCH)

        @watch.trigger("probe.setup")
        async def setup(self: BoundPlayer, event: Any) -> None:
            await self.commit_skill()
            await self.apply_rule_effect(AfterDamageRecovery(amount=1))
            handles.append(await self.apply_rule_effect(AfterDamageRecovery(one_shot=False)))

        @watch.trigger("healed")
        async def nest(self: BoundPlayer, event: Any) -> None:
            await self.commit_skill()
            applied.append(self.hp)
            if withdraw and len(applied) == 1:
                await self.revoke_rule_effect(handles[0])

    runtime, rules, _, _ = _runtime({}, triggers=RuleBook(_bundle(Host)))
    runtime.grant_skill(B, WATCH)
    drive(runtime, runtime.dispatch("probe.setup", actor=B, targets=(), summary="test setup"))
    drive(runtime, rules.context.resolve_damage(A, B, 2))
    assert applied == ([3] if withdraw else [3, 4])
    drive(runtime, rules.context.resolve_damage(A, B, 1))
    assert applied == ([3] if withdraw else [3, 4, 4])
    assert runtime.player(B).health == (2 if withdraw else 4)
    assert rules.context.rule_effects.is_active(handles[0]) is not withdraw
