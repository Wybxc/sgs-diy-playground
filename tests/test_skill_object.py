from __future__ import annotations

from collections.abc import Iterable
from dataclasses import FrozenInstanceError
from typing import Any, cast

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import InvocationRecord
from sgs.rules.authoring import (
    DAMAGE_AFTER,
    DAMAGE_BEFORE,
    BoundPlayer,
    Damage,
    DamageEditor,
    General,
    ModifierOp,
    ModifierSpec,
    OncePerTurn,
    Skill,
    SkillTag,
    trigger,
)
from sgs.rules.domain import RuleContext
from sgs.rules.sdk import (
    ONCE_PER_TURN_COUNTER,
    ActiveSpec,
    ContentBundle,
    ContentError,
    ContentRegistry,
    ExtensionPackage,
    TriggerSpec,
    ViewAsCapability,
    VirtualCard,
)
from sgs.strategy.policies import DemoPolicy
from tests.helpers import ScriptedPolicy, build_runtime, drive

P1 = PlayerId(1)
P2 = PlayerId(2)


def _bundle(*classes: type[General]) -> ContentBundle:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(name="test.skill-object", version="1", generals=classes),
        digest="e" * 64,
    )
    return registry.resolve()


class _Bystander(General):
    id = "test.skill_object.bystander"
    name = "skill-object-bystander"
    faction = "test"
    max_health = 4


def test_skill_object_snapshots_metadata_and_ordered_capabilities() -> None:
    authored_tags = {SkillTag.LOCKED, SkillTag.LIMITED}
    yinsi = Skill(
        "荫嗣",
        description="测试用多能力技能声明，仅用于验证编译元数据。",
        tags=authored_tags,
    )

    class MultiCapability(General):
        id = "test.skill_object.multi"
        name = "multi-capability"
        faction = "test"
        max_health = 4

        multi = yinsi

        @yinsi.trigger(DAMAGE_AFTER)
        async def after_damage(self: BoundPlayer, event: Damage) -> None:
            del self, event

        @yinsi.modifier()
        def point_correction() -> ModifierSpec:
            return ModifierSpec(
                key="test.skill_object.points",
                layer=0,
                priority=0,
                op=ModifierOp.ADD,
                value=-1,
                reason="测试修正",
            )

        @yinsi.trigger("cards_drawn", priority=3)
        async def after_draw(self: BoundPlayer, event: Any) -> None:
            del self, event

        @yinsi.active(
            offer="测试主动能力",
            when=lambda self: self.is_play_phase(),
            limit=OncePerTurn(),
        )
        async def activate(self: BoundPlayer) -> None:
            del self

    # The declaration's input is a collection; compiled classification is frozen.
    authored_tags.clear()
    compiled = MultiCapability.compile()
    assert len(compiled.skills) == 1
    skill = compiled.skills[0]
    assert skill.id == SkillId("test.skill_object.multi.multi")
    assert yinsi.id is None
    assert compiled.definition.skills == (skill.id,)
    assert skill.name == skill.display_name == "荫嗣"
    assert skill.description == "测试用多能力技能声明，仅用于验证编译元数据。"
    assert skill.tags == frozenset({SkillTag.LOCKED, SkillTag.LIMITED})
    assert [type(capability) for capability in skill.capabilities] == [
        TriggerSpec,
        ModifierSpec,
        TriggerSpec,
        ActiveSpec,
    ]
    first, modifier_spec, second, active_spec = skill.capabilities
    assert isinstance(first, TriggerSpec) and isinstance(second, TriggerSpec)
    assert first.timing == "damage.after" and first.priority == 0 and first.counter is None
    assert first.pattern is DAMAGE_AFTER
    assert second.timing == "cards_drawn" and second.priority == 3
    assert skill.triggers == (first, second)
    assert isinstance(modifier_spec, ModifierSpec) and modifier_spec.value == -1
    assert skill.modifiers == (modifier_spec,)
    assert skill.view_as is None
    assert active_spec is skill.active

    cast_any = cast(Any, skill)
    with pytest.raises(FrozenInstanceError):
        cast_any.display_name = "改名"
    with pytest.raises(FrozenInstanceError):
        cast_any.capabilities = ()


def test_explicit_id_and_single_capability_views_compile_from_the_same_tuple() -> None:
    explicit = Skill("测试显式身份", id="test.skill_object.explicit")

    class Explicit(General):
        id = "test.skill_object.explicit_owner"
        name = "explicit-owner"
        faction = "test"
        max_health = 4

        declaration = explicit

        @explicit.view_as()
        def material(self: BoundPlayer, use: str) -> Iterable[VirtualCard]:
            del self, use
            return ()

    assert explicit.id == SkillId("test.skill_object.explicit")
    skill = Explicit.compile().skills[0]
    assert skill.id == SkillId("test.skill_object.explicit")
    assert skill.name == "测试显式身份" and skill.description == "" and skill.tags == frozenset()
    assert len(skill.capabilities) == 1
    capability = skill.capabilities[0]
    assert isinstance(capability, ViewAsCapability)
    assert skill.view_as is capability.provider
    assert skill.triggers == () and skill.modifiers == () and skill.active is None


def test_standalone_decorator_remains_shorthand_and_may_merge_with_skill_metadata() -> None:
    stable_id = SkillId("test.skill_object.migration")
    object_skill = Skill(
        "迁移中的技能",
        id=stable_id,
        description="两种声明写法在一次编译中合并。",
        tags=(SkillTag.AWAKENING,),
    )

    class MixedAuthoring(General):
        id = "test.skill_object.mixed_owner"
        name = "mixed-authoring"
        faction = "test"
        max_health = 4

        migration = object_skill

        @trigger(stable_id, "迁移中的技能", DAMAGE_AFTER)
        async def standalone_watch(self: BoundPlayer, event: Damage) -> None:
            del self, event

        @object_skill.view_as()
        def converted(self: BoundPlayer, use: str) -> Iterable[VirtualCard]:
            del self, use
            return ()

        @object_skill.trigger("cards_drawn")
        async def object_watch(self: BoundPlayer, event: Any) -> None:
            del self, event

    skill = MixedAuthoring.compile().skills[0]
    assert skill.id == stable_id
    assert skill.name == "迁移中的技能"
    assert skill.description == "两种声明写法在一次编译中合并。"
    assert skill.tags == frozenset({SkillTag.AWAKENING})
    # The Skill attribute appears first in the class body, so its methods are
    # expanded before the later standalone shorthand method.
    assert [type(capability) for capability in skill.capabilities] == [
        ViewAsCapability,
        TriggerSpec,
        TriggerSpec,
    ]
    object_watcher, standalone_watcher = skill.triggers
    assert object_watcher.timing == "cards_drawn"
    assert standalone_watcher.timing == "damage.after"


def test_invalid_skill_declarations_fail_at_author_boundary() -> None:
    for invalid in ("", "   ", 7):
        with pytest.raises(ContentError, match="non-empty display name"):
            Skill(cast(Any, invalid))
    with pytest.raises(ContentError, match="non-empty skill id"):
        Skill("测试", id="  ")
    for description in (None, 3):
        with pytest.raises(ContentError, match="description must be a string"):
            Skill("测试", description=cast(Any, description))
    for tags in (5, "locked", [SkillTag.LOCKED, "locked"], ["LIMITED"]):
        with pytest.raises(ContentError, match="tags"):
            Skill("测试", tags=cast(Any, tags))

    declaration = Skill("测试")
    with pytest.raises(ContentError, match="plain method"):
        declaration.view_as()(cast(Any, 42))
    with pytest.raises(ContentError, match="only one skill capability"):
        declaration.trigger("cards_drawn")(declaration.modifier()(_empty_modifier))

    class Empty(General):
        id = "test.skill_object.empty"
        name = "empty-skill"
        faction = "test"
        max_health = 4

        empty = declaration

    with pytest.raises(ContentError, match="declares no behaviour"):
        Empty.compile()


def test_skill_object_cannot_be_reused_and_conflicting_declarations_fail() -> None:
    shared = Skill("共享声明")

    class FirstOwner(General):
        id = "test.skill_object.first"
        name = "first-owner"
        faction = "test"
        max_health = 4

        first_declaration = shared

        @shared.trigger("cards_drawn")
        async def watch(self: BoundPlayer, event: Any) -> None:
            del self, event

    class SecondOwner(General):
        id = "test.skill_object.second"
        name = "second-owner"
        faction = "test"
        max_health = 4

        second_declaration = shared

    with pytest.raises(ContentError, match="exactly one General class attribute"):
        FirstOwner.compile()
    with pytest.raises(ContentError, match="exactly one General class attribute"):
        SecondOwner.compile()
    with pytest.raises(ContentError, match="while declaring the class"):
        shared.trigger("cards_drawn")(_late_handler)

    stable_id = "test.skill_object.duplicate"
    left = Skill("重名技能", id=stable_id)
    right = Skill("重名技能", id=stable_id)

    class Duplicate(General):
        id = "test.skill_object.duplicate_owner"
        name = "duplicate-owner"
        faction = "test"
        max_health = 4

        left_declaration = left
        right_declaration = right

        @left.trigger("cards_drawn")
        async def left_watch(self: BoundPlayer, event: Any) -> None:
            del self, event

        @right.trigger("cards_drawn")
        async def right_watch(self: BoundPlayer, event: Any) -> None:
            del self, event

    with pytest.raises(ContentError, match="multiple Skill declarations"):
        Duplicate.compile()

    fresh = Skill("重名技能", id=stable_id)
    alias = Skill("另一名称", id=stable_id)

    class FreshConflict(General):
        id = "test.skill_object.fresh_conflicting_owner"
        name = "fresh-conflicting-owner"
        faction = "test"
        max_health = 4

        original = fresh
        alias_declaration = alias

        @fresh.trigger("cards_drawn")
        async def first_watch(self: BoundPlayer, event: Any) -> None:
            del self, event

        @alias.trigger("cards_drawn")
        async def second_watch(self: BoundPlayer, event: Any) -> None:
            del self, event

    with pytest.raises(ContentError, match="conflicting display names"):
        FreshConflict.compile()


def test_tagged_multi_trigger_skill_runs_by_its_capabilities_not_by_tag() -> None:
    skill_id = SkillId("test.skill_object.reactive")
    before_amounts: list[int] = []
    accepted_amounts: list[int] = []
    answers = iter((False, True))

    def choose(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        del observation
        assert request.context.reason == f"{skill_id}/activate"
        assert [option.label for option in view.options] == ["发动", "不发动"]
        return pick(view.options[0 if next(answers) else 1].handle)

    reactive = Skill(
        "测试双时点",
        id=skill_id,
        description="同一技能分别观察伤害前与伤害后；标签本身不产生提交。",
        tags=(SkillTag.LOCKED,),
    )

    class Reactive(General):
        id = "test.skill_object.reactive_owner"
        name = "reactive-owner"
        faction = "test"
        max_health = 4

        declaration = reactive

        @reactive.trigger(
            DAMAGE_AFTER.where(lambda owner, event: event.target == owner.id),
            limit=OncePerTurn(),
        )
        async def limited_after(self: BoundPlayer, event: Damage) -> None:
            accepted = await self.invoke(
                "是否记录这次伤害？",
                accept_label="发动",
                decline_label="不发动",
                key="activate",
            )
            if accepted:
                accepted_amounts.append(event.amount)

        @reactive.trigger(DAMAGE_BEFORE.where(lambda owner, event: event.target == owner.id))
        async def observe_before(self: BoundPlayer, event: DamageEditor) -> None:
            # Plain observation and returning never commits or charges usage.
            before_amounts.append(event.proposal.amount)

    runtime, _rules, recorder = build_runtime(
        generals=("skill-object-bystander", "reactive-owner"),
        bundle=_bundle(_Bystander, Reactive),
        policies={P1: DemoPolicy(1), P2: ScriptedPolicy(choose)},
    )
    damage = RuleContext.wrap(runtime).damage

    assert drive(runtime, damage(P1, P2, 1)).dealt == 1
    assert before_amounts == [1] and accepted_amounts == []
    first = [record for record in recorder.ordered() if isinstance(record, InvocationRecord)]
    # Before: opportunity/started/completed without commit. After: the invoke
    # decision was declined, so it too records no commit and leaves usage open.
    assert [(record.status, record.owner, record.skill) for record in first] == [
        ("opportunity", P2, skill_id),
        ("started", P2, skill_id),
        ("completed", P2, skill_id),
        ("opportunity", P2, skill_id),
        ("started", P2, skill_id),
        ("declined", P2, skill_id),
        ("completed", P2, skill_id),
    ]
    assert runtime.counter(P2, 1, ONCE_PER_TURN_COUNTER) == 0

    assert drive(runtime, damage(P1, P2, 2)).dealt == 2
    assert before_amounts == [1, 2] and accepted_amounts == [2]
    assert runtime.counter(P2, 1, ONCE_PER_TURN_COUNTER) == 1
    stages = [record for record in recorder.ordered() if isinstance(record, InvocationRecord)]
    remaining = stages[len(first) :]
    assert [record.status for record in remaining] == [
        "opportunity",
        "started",
        "completed",  # the before-side, still obligation-free
        "opportunity",
        "started",
        "committed",
        "completed",
    ]
    assert len({record.instance for record in stages}) == 1


def _empty_modifier() -> tuple[()]:
    return ()


async def _late_handler(self: BoundPlayer, event: Any) -> None:
    del self, event
