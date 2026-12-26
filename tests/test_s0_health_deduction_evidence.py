"""Independent chronology for sn=118 H/I/J, including the gap across dying."""

from __future__ import annotations

from typing import Any

import pytest

from generals.huang_gai import KUROU, HuangGai
from sgs.contracts.ids import SkillId
from sgs.contracts.trace import EventRecord
from sgs.rules.authoring import (
    DYING_SETTLED,
    BoundPlayer,
    DeductionTiming,
    DeductionWindow,
    General,
    Skill,
    TriggerActivation,
    deduction_window,
)
from sgs.rules.domain import ChangeMaxHealth, LoseHealth, RuleContext
from sgs.rules.sdk import RuleBook
from sgs.rules.standard_military.actions import (
    UseActive,
    execute_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.play import ClosedPlayRules
from tests.helpers import drive, enter_play
from tests.test_rule_dying_terminal_entry import _victory
from tests.test_standard_military_identity_rules import P1, P2, P4, _identity_runtime
from tests.test_trigger_limits import _bundle

WATCH = SkillId("test.deduction/watch")
BEFORE = SkillId("test.deduction/prepare")
AFTER = SkillId("test.deduction/restore")
MANDATORY = TriggerActivation.MANDATORY


class Witness(General):
    id = "test.deduction"
    name = "观澜"
    faction = "test"
    max_health = 4
    watch = Skill("记录", id=WATCH)
    prepare = Skill("先补", id=BEFORE)
    restore = Skill("回护", id=AFTER)

    @watch.trigger(DYING_SETTLED, activation=MANDATORY)
    async def rescue_complete(self: BoundPlayer, event: Any) -> None:
        assert event.timing == "dying.settled"

    @watch.trigger(deduction_window(DeductionTiming.LOSS_BEFORE), activation=MANDATORY)
    async def starting(self: BoundPlayer, fact: DeductionWindow) -> None:
        assert fact.cause == "loss" and fact.reduced is None
        assert fact.source_skill in (None, KUROU)

    @watch.trigger(deduction_window(DeductionTiming.BEFORE), activation=MANDATORY)
    async def before(self: BoundPlayer, fact: DeductionWindow) -> None:
        assert fact.reduced is None

    @watch.trigger(deduction_window(DeductionTiming.APPLYING), activation=MANDATORY)
    async def applying(self: BoundPlayer, fact: DeductionWindow) -> None:
        assert fact.after is None

    @watch.trigger(deduction_window(DeductionTiming.AFTER), activation=MANDATORY)
    async def after(self: BoundPlayer, fact: DeductionWindow) -> None:
        assert fact.reduced is not None and fact.reduced <= fact.amount

    @watch.trigger(deduction_window(DeductionTiming.SETTLED), activation=MANDATORY)
    async def settled(self: BoundPlayer, fact: DeductionWindow) -> None:
        assert fact.after is not None

    @watch.trigger(deduction_window(DeductionTiming.LOSS_AFTER), activation=MANDATORY)
    async def lost(self: BoundPlayer, fact: DeductionWindow) -> None:
        assert fact.cause == "loss" and fact.source is None

    @watch.trigger(deduction_window(DeductionTiming.LOSS_SETTLED), activation=MANDATORY)
    async def done(self: BoundPlayer, fact: DeductionWindow) -> None:
        assert fact.cause == "loss" and fact.reduced is not None

    @prepare.trigger(
        deduction_window(DeductionTiming.APPLYING).where(lambda owner, fact: fact.health == 1),
        activation=MANDATORY,
    )
    async def early(self: BoundPlayer, fact: DeductionWindow) -> None:
        await self.recover(self.player(fact.target), 1)

    @restore.trigger(
        deduction_window(DeductionTiming.AFTER).where(lambda owner, fact: fact.health == 0),
        activation=MANDATORY,
    )
    async def late(self: BoundPlayer, fact: DeductionWindow) -> None:
        await self.recover(self.player(fact.target), 1)


def _table(*grants: SkillId, peach: bool = False):
    runtime, _, recorder, _ = _identity_runtime({2: ("桃",)} if peach else {})
    runtime.triggers = RuleBook(_bundle(Witness, HuangGai))
    for skill in grants:
        runtime.grant_skill(P2, skill)
    enter_play(runtime, P1, 1)
    return runtime, RuleContext.wrap(runtime), recorder


def _events(recorder: Any) -> list[EventRecord]:
    return [e for e in recorder.ordered() if isinstance(e, EventRecord)]


def _stages(recorder: Any) -> list[EventRecord]:
    return [
        e for e in _events(recorder) if e.timing.startswith(("health.loss.", "health.deduction."))
    ]


def test_kurou_rescue_finishes_between_deduction_and_loss_aftermath_then_draws() -> None:
    runtime, _, recorder = _table(WATCH, peach=True)
    runtime.grant_skill(P1, KUROU)
    runtime.player(P1).health = 1
    rules = ClosedPlayRules(runtime)
    (offer,) = [
        a
        for a in generate_play_actions(rules, P1).iter_actions()
        if isinstance(a, UseActive) and a.skill == KUROU
    ]
    drive(runtime, execute_play_action(rules, P1, offer))
    stages = _stages(recorder)
    assert [e.timing for e in stages] == [
        "health.loss.before",
        "health.deduction.before",
        "health.deduction.applying",
        "health.deduction.after",
        "health.deduction.settled",
        "health.loss.after",
        "health.loss.settled",
    ]
    assert all(e.source_skill == KUROU and e.targets == (P1,) for e in stages)
    assert [e.payload["health"] for e in stages] == [1, 1, 1, 0, 1, 1, 1]
    assert [(e.payload["before"], e.payload["after"]) for e in stages[3:]] == [(1, 0)] * 4
    timings = [e.timing for e in _events(recorder)]
    assert not any(t.startswith("damage.") for t in timings)
    order = [
        "health.deduction.applying",
        "health.changed",
        "health.deduction.after",
        "dying.enter",
        "health.changed",
        "healed",
        "dying.settled",
        "health.deduction.settled",
        "health.loss.settled",
        "cards_drawn",
    ]
    assert [t for t in timings if t in order] == order
    assert len(runtime.state.hand(P1)) == 2 and not runtime.state.hand(P2)
    assert runtime.state.invariant_violations() == []


def test_live_recheck_on_both_sides_of_damage_deduction_avoids_spurious_dying() -> None:
    runtime, ctx, recorder = _table(WATCH, BEFORE, AFTER)
    runtime.player(P4).health = 1
    outcome = drive(runtime, ctx.damage(P1, P4, 3))
    assert (outcome.dealt, outcome.hp_before, outcome.hp_reduced) == (3, 2, 2)
    assert (outcome.hp_after_application, outcome.hp_after_resolution) == (0, 1)
    assert outcome.dying is None
    stages = _stages(recorder)
    assert [e.timing for e in stages] == [
        "health.deduction.before",
        "health.deduction.applying",
        "health.deduction.after",
        "health.deduction.settled",
    ]
    assert [e.payload["health"] for e in stages] == [1, 1, 0, 1]
    assert all(e.payload["source"] == 1 and e.payload["cause"] == "damage" for e in stages)
    assert not any(e.timing == "dying.enter" for e in _events(recorder))
    (damage_after,) = [e for e in _events(recorder) if e.timing == "damage.after"]
    assert stages[-1].seq < damage_after.seq


def test_ordinary_death_keeps_after_windows_for_surviving_grants_only() -> None:
    runtime, ctx, recorder = _table(WATCH)
    runtime.player(P4).health = 2
    drive(runtime, LoseHealth(P4, 5, reason="excess loss").bind(ctx))
    assert not runtime.player(P4).alive and runtime.player(P4).health == 0
    stages = _stages(recorder)
    assert [e.payload["alive"] for e in stages] == [True] * 4 + [False] * 3
    assert all((e.payload["before"], e.payload["after"]) == (2, 0) for e in stages[3:])
    (death,) = [e for e in _events(recorder) if e.timing == "death"]
    assert stages[3].seq < death.seq < stages[4].seq
    assert runtime.terminal is None


@pytest.mark.parametrize("damage", [False, True])
def test_wrap_uses_identity_profile_and_instant_victory_absorbs_settled_windows(
    damage: bool,
) -> None:
    runtime, ctx, recorder = _table(WATCH)
    runtime.player(P1).health = 1
    operation = ctx.damage(P4, P1, 2) if damage else LoseHealth(P1, 2, reason="loss").bind(ctx)

    async def caller() -> None:
        await operation
        raise AssertionError("terminal returned into a suspended caller")

    result = drive(runtime, caller())
    assert result == _victory() and runtime.terminal == result
    assert _stages(recorder)[-1].timing == "health.deduction.after"
    assert not any(e.timing == "damage.after" for e in _events(recorder))
    if damage:
        (before,) = [e for e in _events(recorder) if e.timing == "damage.before"]
        assert before.payload["health_after"] == 0


def test_clamp_and_healing_do_not_synthesize_loss_or_deduction() -> None:
    runtime, ctx, recorder = _table(WATCH)
    drive(runtime, ChangeMaxHealth(P4, -1, reason="ceiling").bind(ctx))
    runtime.change_health(P4, -1, reason="setup")
    drive(runtime, ctx.recover_health(P4, 1, reason="other"))
    assert len([e for e in _events(recorder) if e.timing == "health.changed"]) == 2
    assert not _stages(recorder)
