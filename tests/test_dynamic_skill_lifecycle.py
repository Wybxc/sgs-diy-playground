"""Author-API dynamic skill grants, revocations and independent effect lifetimes."""

from __future__ import annotations

from typing import Any

import pytest

from sgs.contracts.ids import PlayerId, SkillId
from sgs.rules.authoring import (
    BoundPlayer,
    General,
    ResponseRuleModifier,
    ResponseRuleOp,
    Skill,
)
from sgs.rules.domain import (
    ResponsePurpose,
    RuleViolation,
    rule_effect_ledger,
)
from sgs.rules.sdk import ContentBundle, ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.actions import (
    UseActive,
    execute_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.basic import SLASH, BasicCardRules, BasicUseStatus
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime

P1, P2 = PlayerId(1), PlayerId(2)

CONTROL_SKILL = SkillId("test.lifecycle.control")
GRANTED_SKILL = SkillId("test.lifecycle.granted")
EFFECT_SKILL = SkillId("test.lifecycle.effect")

GRANT_TWO = "test.lifecycle/grant-two"
REVOKE_FIRST = "test.lifecycle/revoke-first"
REVOKE_SECOND = "test.lifecycle/revoke-second"
REVOKE_MISSING = "test.lifecycle/revoke-missing"
PING = "test.lifecycle/ping"
APPLY_AND_REVOKE_SELF = "test.lifecycle/apply-and-revoke-self"


def _bundle(*classes: type[General]) -> ContentBundle:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.dynamic-lifecycle",
            version="1",
            generals=classes,
        ),
        digest="9" * 64,
    )
    return registry.resolve()


class _Controller(General):
    id = "test.lifecycle.controller"
    name = "lifecycle-controller"
    faction = "test"
    max_health = 4

    control = Skill("授予控制", id=CONTROL_SKILL)

    @control.trigger(GRANT_TWO)
    async def grant_two(self: BoundPlayer, event: Any) -> None:
        del event
        await self.commit_skill()
        target = self.player(P2)
        first = await target.grant_skill(GRANTED_SKILL)
        second = await target.grant_skill(GRANTED_SKILL)
        await self.set_counter("first", first)
        await self.set_counter("second", second)

    @control.trigger(REVOKE_FIRST)
    async def revoke_first(self: BoundPlayer, event: Any) -> None:
        del event
        await self.commit_skill()
        await self.player(P2).revoke_skill(self.counter("first"), message="测试：撤销首个授予")
        await self.set_counter("first", 0)

    @control.trigger(REVOKE_SECOND)
    async def revoke_second(self: BoundPlayer, event: Any) -> None:
        del event
        await self.commit_skill()
        await self.player(P2).revoke_skill(self.counter("second"), message="测试：撤销第二个授予")
        await self.set_counter("second", 0)

    @control.trigger(REVOKE_MISSING)
    async def revoke_missing(self: BoundPlayer, event: Any) -> None:
        del event
        await self.commit_skill()
        await self.revoke_skill(999999)


class _Granted(General):
    id = "test.lifecycle.granted-general"
    name = "lifecycle-granted"
    faction = "test"
    max_health = 4

    granted = Skill("临时授予", id=GRANTED_SKILL)

    @granted.trigger(PING)
    async def ping(self: BoundPlayer, event: Any) -> None:
        del event
        await self.commit_skill()
        await self.set_counter("pinged", self.counter("pinged") + 1)

    @granted.active(offer="测试：施加持续响应规则后撤销自身授予", when=lambda self: True)
    async def apply_and_revoke(self: BoundPlayer) -> None:
        await self.apply_rule_effect(
            ResponseRuleModifier(
                op=ResponseRuleOp.FORBID,
                when=lambda query: (
                    query.purpose is ResponsePurpose.EVADE and query.responder.id == P2
                ),
                layer=50,
                reason="测试：独立持续效果",
            )
        )
        await self.revoke_skill(self.instance, message="测试：来源技能自行离场")


def _runtime_for(*classes: type[General]) -> tuple[Any, Any, dict[int, list[Any]]]:
    runtime, _rules, recorder, ids = _runtime({1: (SLASH,), 2: ()}, seats=(1, 2))
    runtime.triggers = RuleBook(_bundle(*classes))
    return runtime, recorder, ids


def _trigger(runtime: Any, timing: str) -> None:
    drive(runtime, runtime.dispatch(timing, actor=P1, targets=(), summary=timing))


def _active_action(rules: BasicCardRules, player: PlayerId, skill: SkillId) -> UseActive:
    matches = [
        action
        for action in generate_play_actions(rules, player).iter_actions()
        if isinstance(action, UseActive) and action.skill == skill
    ]
    assert len(matches) == 1
    return matches[0]


def test_dynamic_grants_coexist_and_are_revoked_by_author_api() -> None:
    runtime, _recorder, _ids = _runtime_for(_Controller, _Granted)
    runtime.grant_skill(P1, CONTROL_SKILL)

    _trigger(runtime, GRANT_TWO)

    grants = list(runtime.state.players[P2].skills)
    assert [(grant.instance, grant.skill) for grant in grants] == [
        (2, GRANTED_SKILL),
        (3, GRANTED_SKILL),
    ]

    _trigger(runtime, PING)
    assert runtime.counter(P2, 2, "pinged") == 1
    assert runtime.counter(P2, 3, "pinged") == 1

    _trigger(runtime, REVOKE_FIRST)
    assert [(grant.instance, grant.skill) for grant in runtime.state.players[P2].skills] == [
        (3, GRANTED_SKILL)
    ]
    _trigger(runtime, PING)
    assert runtime.counter(P2, 2, "pinged") == 1
    assert runtime.counter(P2, 3, "pinged") == 2

    _trigger(runtime, REVOKE_SECOND)
    assert runtime.state.players[P2].skills == []
    _trigger(runtime, PING)
    assert runtime.counter(P2, 3, "pinged") == 2


def test_revoking_missing_grant_is_rule_violation_not_silent_success() -> None:
    runtime, _recorder, _ids = _runtime_for(_Controller, _Granted)
    runtime.grant_skill(P1, CONTROL_SKILL)

    with pytest.raises(RuleViolation, match="does not hold skill grant instance"):
        _trigger(runtime, REVOKE_MISSING)


def test_effect_survives_source_grant_revoked_by_author_api() -> None:
    runtime, _recorder, ids = _runtime_for(_Granted)
    instance = runtime.grant_skill(P2, GRANTED_SKILL)
    rules = BasicCardRules(runtime)
    enter_play(runtime, 2, 1)
    active = _active_action(rules, P2, GRANTED_SKILL)

    drive(runtime, execute_play_action(rules, P2, active))

    assert runtime.state.grant_of(P2, instance) is None
    [effect] = rule_effect_ledger(runtime).active
    assert str(effect.source).startswith(f"skill:{GRANTED_SKILL}#instance:{instance}@invocation:")

    enter_play(runtime, 1, 2)
    outcome = drive(runtime, rules.use_slash(P1, ids[1][0], P2))
    assert outcome.status is BasicUseStatus.DAMAGED
    assert runtime.state.players[P2].health == 3
