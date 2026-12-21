"""Formal effects require an explicitly committed skill invocation."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any, cast

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import InvocationRecord
from sgs.engine.state import Card, ZoneKind, ZoneRef
from sgs.rules.authoring import (
    DAMAGE_AFTER,
    BoundPlayer,
    Damage,
    General,
    OncePerTurn,
    Skill,
    add_mark,
    set_mark,
    trigger,
)
from sgs.rules.domain import (
    CapabilityCategory,
    DisableCapabilities,
    RuleContext,
    RuleViolation,
    SkillContext,
)
from sgs.rules.domain.cardplay import CardOperation
from sgs.rules.domain.cardrequest import CardRequest
from sgs.rules.sdk import (
    ONCE_PER_TURN_COUNTER,
    ContentRegistry,
    ExtensionPackage,
    SkillDef,
)
from tests.helpers import ScriptedPolicy, build_runtime, drive
from tests.test_trigger_limits import _bundle

P1, P2 = PlayerId(1), PlayerId(2)


class Bystander(General):
    id = "test.invocation_commit_permissions.bystander"
    name = "commit-bystander"
    faction = "test"
    max_health = 4


def test_optional_limited_trigger_cannot_draw_without_committing_activation() -> None:
    skill = SkillId("test.invocation_commit_permissions.direct_draw")

    class DirectDraw(General):
        id = "test.invocation_commit_permissions.direct_draw_general"
        name = "direct-draw"
        faction = "test"
        max_health = 4

        @trigger(
            skill,
            "direct draw without commit",
            DAMAGE_AFTER.where(lambda self, event: event.target == self.id),
            limit=OncePerTurn(),
        )
        async def watch(self: BoundPlayer, event: Damage) -> None:
            del event
            await self.draw(1)

    runtime, _rules, recorder = build_runtime(
        generals=("commit-bystander", "direct-draw"),
        bundle=_bundle(DirectDraw, Bystander),
    )
    before_hand = runtime.state.hand(P2)
    with pytest.raises(RuleViolation, match="before commit"):
        drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 1))

    assert runtime.state.players[P2].health == 3
    assert runtime.state.hand(P2) == before_hand
    assert runtime.counter(P2, 1, ONCE_PER_TURN_COUNTER) == 0
    stages = [
        record.status
        for record in recorder.ordered()
        if isinstance(record, InvocationRecord) and record.skill == skill
    ]
    assert stages == ["opportunity", "started", "failed"]


def test_declined_invocation_cannot_continue_with_effects() -> None:
    skill = SkillId("test.invocation_commit_permissions.declined_draw")
    answers = iter((False, True))
    blocked: list[str] = []

    def choose(_observation: Observation, _request: DecisionRequest, view: ChoiceView) -> Selection:
        assert view.kind == "options"
        answer = next(answers)
        return pick(view.options[0 if answer else 1].handle)

    class DeclinedThenGuard(General):
        id = "test.invocation_commit_permissions.declined_general"
        name = "declined-guard"
        faction = "test"
        max_health = 4

        @trigger(
            skill,
            "declined draw",
            DAMAGE_AFTER.where(lambda self, event: event.target == self.id),
            limit=OncePerTurn(),
        )
        async def watch(self: BoundPlayer, event: Damage) -> None:
            del event
            accepted = await self.invoke(
                "是否发动？",
                accept_label="发动",
                decline_label="不发动",
            )
            if not accepted:
                try:
                    await self.draw(1)
                except RuleViolation as error:
                    blocked.append(str(error))
                return
            await self.draw(1)

    runtime, _rules, recorder = build_runtime(
        generals=("commit-bystander", "declined-guard"),
        policies={P2: ScriptedPolicy(choose)},
        bundle=_bundle(DeclinedThenGuard, Bystander),
    )
    damage = RuleContext.wrap(runtime).damage

    drive(runtime, damage(P1, P2, 1))
    assert runtime.state.hand(P2) == ()
    assert runtime.counter(P2, 1, ONCE_PER_TURN_COUNTER) == 0
    assert len(blocked) == 1 and "before commit (state=declined)" in blocked[0]

    drive(runtime, damage(P1, P2, 1))
    assert len(runtime.state.hand(P2)) == 1
    assert runtime.counter(P2, 1, ONCE_PER_TURN_COUNTER) == 1
    assert len(blocked) == 1
    stages = [
        record.status
        for record in recorder.ordered()
        if isinstance(record, InvocationRecord) and record.skill == skill
    ]
    assert stages == [
        "opportunity",
        "started",
        "declined",
        "completed",
        "opportunity",
        "started",
        "committed",
        "completed",
    ]


def test_uncommitted_handler_cannot_mutate_any_domain_effect_family() -> None:
    skill = SkillId("test.invocation_commit_permissions.all_families")
    grant = SkillId("test.invocation_commit_permissions.granted")
    existing = SkillId("test.invocation_commit_permissions.existing")
    errors: list[str] = []

    class EffectFamilies(General):
        id = "test.invocation_commit_permissions.families_general"
        name = "effect-families"
        faction = "test"
        max_health = 4

        @trigger(
            skill,
            "all effect families",
            DAMAGE_AFTER.where(lambda self, event: event.target == self.id),
        )
        async def watch(self: BoundPlayer, event: Damage) -> None:
            del event
            context = cast(SkillContext, self._context)
            assert not context.committed
            checked: tuple[tuple[str, Callable[[], Awaitable[Any]]], ...] = (
                ("draw", lambda: self.draw(1)),
                ("damage", lambda: self.damage(self.player(P1), 1)),
                ("grant", lambda: self.grant_skill(grant)),
                ("revoke", lambda: self.revoke_skill(existing)),
                ("counter", lambda: self.set_counter("probe", 1)),
                ("set-mark", lambda: set_mark(self, "probe", 3)),
                ("add-mark", lambda: add_mark(self, "probe", 1)),
                (
                    "rule-effect",
                    lambda: self.apply_rule_effect(DisableCapabilities(CapabilityCategory.ARMOR)),
                ),
                (
                    "generated-use",
                    lambda: self.request_generated_card_use(
                        self,
                        "杀",
                        (P1,),
                        reason="uncommitted generated use",
                    ),
                ),
                ("extra-turn", lambda: self.schedule_extra_turn()),
            )
            assert not context.committed
            for label, pending in checked:
                try:
                    await pending()
                except RuleViolation as error:
                    errors.append(f"{label}: {error}")
                else:
                    raise AssertionError(f"{label} unexpectedly executed before commit")

    runtime, _rules, _recorder = build_runtime(
        generals=("commit-bystander", "effect-families"),
        bundle=_bundle_with_declared_skills(EffectFamilies, Bystander, grant, existing),
    )
    state = runtime.state
    existing_instance = runtime.grant_skill(P2, existing)
    runtime.set_counter(P2, existing_instance, "probe", 0)
    before = state.snapshot()

    drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 1))

    assert len(errors) == 10
    assert all("before commit" in error for error in errors)
    after = state.snapshot()
    before["players"]["2"]["health"] -= 1
    assert after == before
    assert runtime.counter(P2, existing_instance, "probe") == 0
    grant_record = state.grant_of(P2, existing_instance)
    assert grant_record is not None and grant_record.skill == existing
    assert state.counters.get((P2, 2, "probe"), 0) == 0
    assert not [card for card in state.cards_in(ZoneRef(ZoneKind.DISCARD))]


def _bundle_with_declared_skills(
    *generals_and_skills: Any,
) -> Any:
    *generals, grant, existing = generals_and_skills
    registry = ContentRegistry()
    package = ExtensionPackage.from_generals(
        name="test.invocation-commit-permissions",
        version="1",
        generals=tuple(generals),
    )
    package = ExtensionPackage(
        name=package.name,
        version=package.version,
        skills=(
            *package.skills,
            SkillDef(grant, "granted probe"),
            SkillDef(existing, "existing probe"),
        ),
        generals=package.generals,
    )
    registry.install(package, digest="7" * 64)
    return registry.resolve()


def test_mandatory_trigger_commits_before_running_effects() -> None:
    from sgs.rules.authoring import TriggerActivation

    skill = SkillId("test.invocation_commit_permissions.mandatory")
    seen_committed: list[bool] = []

    class MandatoryDraw(General):
        id = "test.invocation_commit_permissions.mandatory_general"
        name = "mandatory-draw"
        faction = "test"
        max_health = 4

        @trigger(
            skill,
            "mandatory draw",
            DAMAGE_AFTER.where(lambda self, event: event.target == self.id),
            limit=OncePerTurn(),
            activation=TriggerActivation.MANDATORY,
        )
        async def watch(self: BoundPlayer, event: Damage) -> None:
            del event
            seen_committed.append(cast(SkillContext, self._context).committed)
            await self.draw(1)

    runtime, _rules, recorder = build_runtime(
        generals=("commit-bystander", "mandatory-draw"),
        bundle=_bundle(MandatoryDraw, Bystander),
    )

    drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 1))

    assert seen_committed == [True]
    assert len(runtime.state.hand(P2)) == 1
    assert runtime.counter(P2, 1, ONCE_PER_TURN_COUNTER) == 1
    stages = [
        record.status
        for record in recorder.ordered()
        if isinstance(record, InvocationRecord) and record.skill == skill
    ]
    assert stages == ["opportunity", "started", "committed", "completed"]


def test_uncommitted_trigger_cannot_open_committed_response_assistance_scope() -> None:
    outer = SkillId("test.invocation_commit_permissions.assist_outer")
    assist = SkillId("test.invocation_commit_permissions.assist")
    decisions: list[tuple[PlayerId, str]] = []

    def choose(
        _observation: Observation,
        request: DecisionRequest,
        view: ChoiceView,
    ) -> Selection:
        decisions.append((request.context.player, request.context.reason))
        assert view.kind == "optional"
        assert len(view.children) == 1 and len(view.children[0].options) == 1
        return Selection(
            "some",
            items=(pick(view.children[0].options[0].handle),),
        )

    class AssistingProbe(General):
        id = "test.invocation_commit_permissions.assisting_probe"
        name = "assisting-probe"
        faction = "test"
        max_health = 4

        assistance = Skill("协助探针", id=assist, description="测试响应协助")

        @assistance.response_assist(
            names=("闪",),
            operations=(CardOperation.PLAY,),
            reason="测试响应协助",
        )
        def allow(
            self: BoundPlayer,
            helper: BoundPlayer,
            request: CardRequest,
        ) -> bool:
            del request
            return helper.id == P1

        @trigger(
            outer,
            "uncommitted assistance request",
            DAMAGE_AFTER.where(lambda self, event: event.target == self.id),
        )
        async def watch(self: BoundPlayer, event: Damage) -> None:
            del event
            context = cast(SkillContext, self._context)
            await context.request_card(
                CardRequest(
                    player=self.id,
                    names=frozenset({"闪"}),
                    operation=CardOperation.PLAY,
                    prompt="是否提供响应牌？",
                    options_prompt="选择响应牌",
                    label_prefix="提供",
                    reason="测试未提交请求协助",
                )
            )

    runtime, _rules, recorder = build_runtime(
        generals=("commit-bystander", "assisting-probe"),
        cards=(
            Card(CardId(1), "闪", "heart", 2),
            Card(CardId(2), "杀", "spade", 7),
        ),
        hands={1: (1,), 2: (2,)},
        policies={
            P1: ScriptedPolicy(choose),
            P2: ScriptedPolicy(choose),
        },
        bundle=_bundle(AssistingProbe, Bystander),
    )

    with pytest.raises(RuleViolation, match="before commit"):
        drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 1))

    assert runtime.state.players[P2].health == 3
    assert runtime.state.hand(P1) == (CardId(1),)
    assert runtime.state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert decisions == [(P2, "测试未提交请求协助")]
    stages = [
        record.status
        for record in recorder.ordered()
        if isinstance(record, InvocationRecord) and record.skill == outer
    ]
    assert stages == ["opportunity", "started", "failed"]
    assert not [
        record
        for record in recorder.ordered()
        if isinstance(record, InvocationRecord) and record.skill == assist
    ]
