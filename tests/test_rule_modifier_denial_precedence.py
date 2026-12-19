"""A later affirmative modifier cannot bypass an active prohibition."""

from __future__ import annotations

from sgs.contracts.ids import PlayerId, SkillId
from sgs.engine.state import SkillGrant
from sgs.rules.sdk import (
    ContentRegistry,
    ExtensionPackage,
    General,
    ModifierOp,
    ModifierSpec,
    RuleBook,
    Skill,
)
from sgs.rules.standard_military.actions import EndPlay, generate_play_actions
from sgs.rules.standard_military.basic import SLASH
from tests.helpers import enter_play
from tests.test_standard_military_basic_rules import _runtime

P1 = PlayerId(1)
STRIKE_LIMIT_KEY = "strike_limit"
DRAW_COUNT_KEY = "draw_count"
DENY = SkillId("test.modifier-denial.deny")
POSITIVE = SkillId("test.modifier-denial.positive")


class _Bystander(General):
    id = "test.modifier_denial.bystander"
    name = "bystander"
    faction = "test"
    max_health = 4


class _Deny(General):
    id = "test.modifier_denial.deny"
    name = "deny"
    faction = "test"
    max_health = 4

    deny_skill = Skill("禁止", id=DENY)

    @deny_skill.modifier()
    def deny() -> tuple[ModifierSpec, ...]:
        return (
            ModifierSpec(
                key=STRIKE_LIMIT_KEY,
                layer=0,
                priority=0,
                op=ModifierOp.PROHIBIT,
                value=0,
                reason="禁止使用【杀】",
            ),
            ModifierSpec(
                key=DRAW_COUNT_KEY,
                layer=0,
                priority=0,
                op=ModifierOp.PROHIBIT,
                value=0,
                reason="禁止摸牌",
            ),
        )


class _Positive(General):
    id = "test.modifier_denial.positive"
    name = "positive"
    faction = "test"
    max_health = 4

    positive_skill = Skill("数值修正", id=POSITIVE)

    @positive_skill.modifier()
    def positive() -> tuple[ModifierSpec, ...]:
        return (
            ModifierSpec(
                key=STRIKE_LIMIT_KEY,
                layer=0,
                priority=100,
                op=ModifierOp.SET,
                value=9,
                reason="提高【杀】次数",
            ),
            ModifierSpec(
                key=DRAW_COUNT_KEY,
                layer=0,
                priority=100,
                op=ModifierOp.ADD,
                value=9,
                reason="增加摸牌数",
            ),
        )


def _book() -> RuleBook:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.modifier-denial",
            version="1",
            generals=(_Deny, _Positive, _Bystander),
        ),
        digest="d" * 64,
    )
    return RuleBook(registry.resolve())


def test_prohibition_survives_higher_priority_affirmative_modifiers() -> None:
    book = _book()
    runtime, rules, _recorder, _ids = _runtime(
        {1: (SLASH,)},
        seats=(1, 2),
        triggers=book,
    )
    state = runtime.state
    state.players[P1].skills.extend((SkillGrant(1, DENY), SkillGrant(2, POSITIVE)))
    result = book.query_modifier(STRIKE_LIMIT_KEY, 1, state, subject=P1)

    assert result.forbidden == ("禁止使用【杀】",)
    assert rules.context.queries.use_limit(P1, "杀") == 0
    assert rules.context.queries.draw_count(P1) == 0
    enter_play(runtime, P1, 1)
    actions = tuple(generate_play_actions(rules, P1).iter_actions())
    assert actions == (EndPlay(P1),)
