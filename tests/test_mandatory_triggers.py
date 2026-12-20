"""Mandatory clauses commit without an activation choice; tags do not decide."""

from __future__ import annotations

from typing import Any

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, InvocationRecord
from sgs.rules.authoring import (
    DAMAGE_AFTER,
    BoundPlayer,
    Damage,
    General,
    OncePerGame,
    OncePerTurn,
    Skill,
    SkillTag,
    TriggerActivation,
    active,
    trigger,
)
from sgs.rules.domain import RuleContext, RuleViolation
from sgs.rules.sdk import (
    ONCE_PER_GAME_COUNTER,
    ONCE_PER_TURN_COUNTER,
    ContentBundle,
    ContentError,
    ContentRegistry,
    ExtensionPackage,
    RuleBook,
)
from tests.helpers import ScriptedPolicy, drive

P1 = PlayerId(1)
P2 = PlayerId(2)


def _bundle(*classes: type[General]) -> ContentBundle:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.mandatory-triggers",
            version="1",
            generals=classes,
        ),
        digest="b" * 64,
    )
    return registry.resolve()


class _Bystander(General):
    id = "test.mandatory_triggers.bystander"
    name = "bystander"
    faction = "test"
    max_health = 4


def _decline_last(
    _observation: Observation,
    _request: DecisionRequest,
    choice: ChoiceView,
) -> Selection:
    if choice.kind == "optional":
        return Selection("none")
    return pick(choice.options[-1].handle)


def _build(
    *classes: type[General],
    generals: tuple[str, str] | None = None,
) -> tuple[Any, RuleBook, Any]:
    from tests.helpers import build_runtime

    return build_runtime(
        generals=("bystander", classes[0].name) if generals is None else generals,
        bundle=_bundle(*classes),
        policies={P1: ScriptedPolicy(_decline_last), P2: ScriptedPolicy(_decline_last)},
    )


def test_mandatory_trigger_auto_commits_and_preserves_internal_choices() -> None:
    skill = SkillId("test.mandatory_triggers.internal_choice")
    branches: list[bool] = []
    calls: list[int] = []

    class MandatoryProbe(General):
        id = "test.mandatory_triggers.internal_probe"
        name = "mandatory-probe"
        faction = "test"
        max_health = 4

        @trigger(
            skill,
            "mandatory probe",
            DAMAGE_AFTER.where(lambda owner, event: event.target == owner.id),
            activation=TriggerActivation.MANDATORY,
            limit=OncePerGame(),
        )
        async def watch(self: BoundPlayer, event: Damage) -> None:
            calls.append(event.amount)
            branches.append(
                await self.confirm(
                    "强制发动后的内部选择",
                    accept_label="选择甲",
                    decline_label="选择乙",
                    key="branch",
                )
            )

    runtime, _rules, recorder = _build(MandatoryProbe, _Bystander)
    outcome = drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 1))

    assert outcome.dealt == 1
    assert calls == [1] and branches == [False]
    stages = [
        record
        for record in recorder.ordered()
        if isinstance(record, InvocationRecord) and record.skill == skill
    ]
    assert [record.status for record in stages] == [
        "opportunity",
        "started",
        "committed",
        "completed",
    ]
    decisions = [record for record in recorder.ordered() if isinstance(record, DecisionRecord)]
    assert len(decisions) == 1
    assert decisions[0].context == f"{skill}/branch"
    assert runtime.counter(P2, 1, ONCE_PER_GAME_COUNTER) == 1
    assert runtime.state.usage_scopes[(P2, 1, ONCE_PER_GAME_COUNTER)] == ("game", 0)

    # A real turn boundary expires turn counters, never the awakening-style
    # game counter. The mandatory trigger is not offered again.
    runtime.set_phase_context(2, P1, "draw")
    assert runtime.counter(P2, 1, ONCE_PER_GAME_COUNTER) == 1
    assert drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 1)).dealt == 1
    assert calls == [1] and branches == [False]
    later = [
        record
        for record in recorder.ordered()
        if isinstance(record, InvocationRecord) and record.skill == skill
    ]
    assert len(later) == 4


def test_mandatory_trigger_cannot_ask_to_invoke_or_decline_after_auto_commit() -> None:
    skill = SkillId("test.mandatory_triggers.cannot_ask")
    rejected: list[str] = []

    class MisuseProbe(General):
        id = "test.mandatory_triggers.misuse_probe"
        name = "misuse-probe"
        faction = "test"
        max_health = 4

        @trigger(
            skill,
            "mandatory misuse",
            DAMAGE_AFTER.where(lambda owner, event: event.target == owner.id),
            activation=TriggerActivation.MANDATORY,
        )
        async def watch(self: BoundPlayer, event: Damage) -> None:
            del event
            with pytest.raises(RuleViolation, match="already recorded committed") as asked:
                await self.invoke("不应询问是否发动", key="activation")
            rejected.append(str(asked.value))
            with pytest.raises(RuleViolation, match="already recorded committed") as committed:
                await self.commit_skill()
            rejected.append(str(committed.value))

    runtime, _rules, recorder = _build(MisuseProbe, _Bystander)
    assert drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 1)).dealt == 1

    assert len(rejected) == 2
    assert not [record for record in recorder.ordered() if isinstance(record, DecisionRecord)]
    assert [
        record.status
        for record in recorder.ordered()
        if isinstance(record, InvocationRecord) and record.skill == skill
    ] == ["opportunity", "started", "committed", "completed"]


def test_locked_tag_does_not_make_an_optional_trigger_mandatory() -> None:
    skill = SkillId("test.mandatory_triggers.mixed_locked")
    forced: list[int] = []
    optional_answers: list[bool] = []

    class MixedLocked(General):
        id = "test.mandatory_triggers.mixed_locked_probe"
        name = "mixed-locked"
        faction = "test"
        max_health = 4

        mixed = Skill("混合条款", id=skill, tags=(SkillTag.LOCKED,))

        @mixed.trigger(DAMAGE_AFTER, priority=1, activation=TriggerActivation.MANDATORY)
        async def forced_clause(self: BoundPlayer, event: Damage) -> None:
            del self
            forced.append(event.amount)

        @mixed.trigger(DAMAGE_AFTER, priority=0)
        async def optional_clause(self: BoundPlayer, event: Damage) -> None:
            del event
            optional_answers.append(await self.invoke("是否发动可选条款？", key="optional"))

    runtime, _rules, recorder = _build(MixedLocked, _Bystander)
    assert drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 1)).dealt == 1

    assert forced == [1] and optional_answers == [False]
    records = [record for record in recorder.ordered() if isinstance(record, InvocationRecord)]
    assert [record.status for record in records] == [
        "opportunity",
        "started",
        "committed",
        "completed",
        "opportunity",
        "started",
        "declined",
        "completed",
    ]
    decisions = [record for record in recorder.ordered() if isinstance(record, DecisionRecord)]
    assert len(decisions) == 1
    assert decisions[0].context == f"{skill}/optional"


def test_awakening_tag_requires_mandatory_once_per_game_trigger_declaration() -> None:
    with pytest.raises(ContentError, match="awakening triggers must declare"):

        class OptionalAwakening(General):
            id = "test.mandatory_triggers.bad_awakening_optional"
            name = "bad-awakening-optional"
            faction = "test"
            max_health = 4

            declaration = Skill("错误觉醒", tags=(SkillTag.AWAKENING,))

            @declaration.trigger(DAMAGE_AFTER)
            async def awaken(self: BoundPlayer, event: Damage) -> None:
                del self, event

        OptionalAwakening.compile()

    with pytest.raises(ContentError, match="awakening triggers must declare"):

        class TurnScopedAwakening(General):
            id = "test.mandatory_triggers.bad_awakening_turn"
            name = "bad-awakening-turn"
            faction = "test"
            max_health = 4

            declaration = Skill("错误觉醒", tags=(SkillTag.AWAKENING,))

            @declaration.trigger(
                DAMAGE_AFTER,
                activation=TriggerActivation.MANDATORY,
                limit=OncePerTurn(),
            )
            async def awaken(self: BoundPlayer, event: Damage) -> None:
                del self, event

        TurnScopedAwakening.compile()

    declared = Skill("正确觉醒", tags=(SkillTag.AWAKENING,))

    class ValidAwakening(General):
        id = "test.mandatory_triggers.valid_awakening"
        name = "valid-awakening"
        faction = "test"
        max_health = 4

        declaration = declared

        @declared.trigger(
            DAMAGE_AFTER,
            activation=TriggerActivation.MANDATORY,
            limit=OncePerGame(),
        )
        async def awaken(self: BoundPlayer, event: Damage) -> None:
            del self, event

    spec = ValidAwakening.compile().skills[0].triggers[0]
    assert spec.activation is TriggerActivation.MANDATORY
    assert spec.counter == ONCE_PER_GAME_COUNTER and spec.counter_scope == "game"


def test_once_per_game_active_survives_turn_change() -> None:
    skill = SkillId("test.mandatory_triggers.once_per_game_active")
    uses: list[PlayerId] = []

    class LimitedActive(General):
        id = "test.mandatory_triggers.once_per_game_active_probe"
        name = "once-per-game-active"
        faction = "test"
        max_health = 4

        @active(
            skill,
            "once per game active",
            offer="探针：每局限一次",
            when=lambda self: True,
            limit=OncePerGame(),
        )
        async def use(self: BoundPlayer) -> None:
            uses.append(self.id)

    runtime, rules, recorder = _build(
        LimitedActive,
        _Bystander,
        generals=("once-per-game-active", "bystander"),
    )
    runtime.set_phase_context(1, P1, "play")

    def activate() -> None:
        requests = rules.active_requests(runtime, runtime.state, P1)
        assert len(requests) == 1
        instance, definition, request = requests[0]
        assert definition.active is not None
        drive(runtime, definition.active.execute(runtime, P1, instance, request))

    activate()
    assert uses == [P1]
    assert runtime.counter(P1, 1, ONCE_PER_GAME_COUNTER) == 1
    assert rules.active_requests(runtime, runtime.state, P1) == ()
    runtime.set_phase_context(2, P1, "play")
    assert runtime.counter(P1, 1, ONCE_PER_GAME_COUNTER) == 1
    assert runtime.counter(P1, 1, ONCE_PER_TURN_COUNTER) == 0
    assert rules.active_requests(runtime, runtime.state, P1) == ()
    stages = [record for record in recorder.ordered() if isinstance(record, InvocationRecord)]
    assert [record.status for record in stages] == ["committed", "started", "completed"]


@pytest.mark.parametrize("invalid", [True, object()])
def test_trigger_activation_and_limit_declarations_are_typed(invalid: Any) -> None:
    with pytest.raises(ContentError, match="activation must be a TriggerActivation"):
        trigger(
            SkillId("test.mandatory_triggers.bad_activation"),
            "bad activation",
            DAMAGE_AFTER,
            activation=invalid,
        )
    with pytest.raises(
        ContentError, match="limit must be OncePerTurn, OncePerPhase, or OncePerGame"
    ):
        trigger(
            SkillId("test.mandatory_triggers.bad_limit"),
            "bad limit",
            DAMAGE_AFTER,
            limit=invalid,
        )
