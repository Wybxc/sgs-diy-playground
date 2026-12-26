"""Direct causes remain distinct from the enclosing skill and subsequent triggers."""

from __future__ import annotations

from typing import Any

import pytest

from generals.hua_tuo import JIJIU, HuaTuo
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import EventRecord, InvocationRecord
from sgs.rules.authoring import HEALTH_CHANGED, BoundPlayer, General, Skill
from sgs.rules.domain import HealthChange
from sgs.rules.sdk import RuleBook
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime
from tests.test_trigger_limits import _bundle

A, B, C = PlayerId(1), PlayerId(2), PlayerId(3)
HURT = SkillId("probe.cause/hurt")
REACT = SkillId("probe.cause/react")
MEND = SkillId("probe.cause/mend")


class Host(General):
    id = "probe.cause"
    name = "归因"
    faction = "test"
    max_health = 4
    hurt = Skill("危机", id=HURT)
    react = Skill("回转", id=REACT)

    mend = Skill("止损", id=MEND)

    @mend.trigger(
        HEALTH_CHANGED.where(lambda owner, fact: fact.target == owner.id and fact.health_delta < 0)
    )
    async def reverse_deduction(self: BoundPlayer, event: HealthChange) -> None:
        await self.commit_skill()
        await self.recover(self, 1)

    @hurt.trigger("probe.hurt")
    async def attack(self: BoundPlayer, event: Any) -> None:
        await self.commit_skill()
        await self.damage(self.player(B), 4)

    @react.trigger(
        HEALTH_CHANGED.where(lambda owner, fact: fact.target == owner.id and fact.health_delta > 0)
    )
    async def on_gain(self: BoundPlayer, event: HealthChange) -> None:
        await self.commit_skill()
        await self.lose_health(1)


@pytest.mark.parametrize("converted", [False, True])
def test_dying_rescue_inside_skill_attributes_card_to_rescuer_and_actual_conversion(
    converted: bool,
) -> None:
    runtime, rules, recorder, cards = _runtime(
        {3: ("无中生有" if converted else "桃",)},
        seats=(1, 2, 3),
        triggers=RuleBook(_bundle(Host, HuaTuo)),
    )
    runtime.grant_skill(A, HURT)
    if converted:
        runtime.grant_skill(C, JIJIU)
    enter_play(runtime, A, 1)
    drive(runtime, runtime.dispatch("probe.hurt", actor=A, targets=(B,), summary="damage"))
    events = [item for item in recorder.records if isinstance(item, EventRecord)]
    [loss, gain] = [item for item in events if item.timing == "health.changed"]
    [heal] = [item for item in events if item.timing == "healed"]
    [opened] = [item for item in events if item.timing == "card_use.opened"]
    [attack] = [
        item
        for item in recorder.records
        if isinstance(item, InvocationRecord) and item.skill == HURT and item.status == "committed"
    ]
    assert loss.source_skill == HURT and loss.payload["health_delta"] == -4
    assert gain.payload["health_delta"] == heal.payload["recovered"] == 1
    assert heal.actor == C and heal.targets == (B,)
    assert opened.payload["materials"] == cards[3] and opened.payload["name"] == "桃"
    for event in (gain, heal):
        assert event.source_skill == (JIJIU if converted else None)
        assert event.invocation_id == attack.invocation_id
        assert event.payload["source_use"] == opened.payload["card_use"]
        effect = rules.context.card_uses.effect(event.payload["source_effect"])
        assert effect.use == opened.payload["card_use"] and effect.target == B
    assert runtime.player(B).health == 1 and runtime.state.invariant_violations() == []


def test_heal_amount_and_after_are_atomic_before_health_gain_triggers_change_hp() -> None:
    runtime, rules, recorder, _ = _runtime({}, triggers=RuleBook(_bundle(Host)))
    runtime.grant_skill(B, REACT)
    runtime.change_health(B, -2, reason="setup")
    result = drive(runtime, rules.context.recover_health(B, 1, actor=A, reason="recover"))
    [heal] = [
        item
        for item in recorder.records
        if isinstance(item, EventRecord) and item.timing == "healed"
    ]
    assert heal.payload["before"] == result.health_before == 2
    assert heal.payload["after"] == result.health_after == 3
    assert heal.payload["recovered"] == result.recovered == 1
    assert runtime.player(B).health == 2


def test_damage_does_not_credit_nested_healing_to_the_atomic_hp_deduction() -> None:
    runtime, rules, recorder, _ = _runtime({}, triggers=RuleBook(_bundle(Host)))
    runtime.grant_skill(B, MEND)
    result = drive(runtime, rules.context.damage(A, B, 5))
    assert (result.dealt, result.hp_before, result.hp_reduced) == (5, 4, 4)
    assert result.hp_after_application == 0
    assert result.hp_after_resolution == 1 and result.dying is None
    events = [item for item in recorder.records if isinstance(item, EventRecord)]
    assert next(e for e in events if e.timing == "damage.before").payload["health_after"] == 0
    assert next(e for e in events if e.timing == "damage.after").payload["health_after"] == 1
    assert all(e.timing != "dying.enter" for e in events)
