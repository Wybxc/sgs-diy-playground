"""Skill-caused material-less card uses share the production card-use protocol."""

from __future__ import annotations

from typing import Any, cast

import pytest

from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.trace import EventRecord, InvocationRecord
from sgs.engine.state import SkillGrant
from sgs.rules.authoring import BoundPlayer, General, RuleViolation, Skill
from sgs.rules.domain import (
    CardEffectStatus,
    GeneratedCardUseExecution,
    RuleContext,
    UseCardRequest,
)
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.actions import (
    UseActive,
    execute_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.tricks import (
    DUEL,
    GeneratedDuelUseOutcome,
    TrickUseStatus,
)
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
GEN_DUEL = SkillId("standard.test-generated-use.gen-duel")
GEN_UNSUPPORTED = SkillId("standard.test-generated-use.unsupported")
CAPTURED: list[GeneratedCardUseExecution[Any]] = []


def _book(*generals: type[General]) -> RuleBook:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.generated-card-use",
            version="1",
            generals=generals,
        ),
        digest="5" * 64,
    )
    return RuleBook(registry.resolve())


class _GeneratedDuelCauser(General):
    id = "test.generated-use.causer"
    name = "generated-use-causer"
    faction = "test"
    max_health = 4

    cause = Skill("借局", id=GEN_DUEL)

    @cause.active(offer="令一名角色对另一名角色使用无实体牌【决斗】", when=lambda self: True)
    async def cause_duel(self: BoundPlayer) -> None:
        execution = await self.request_generated_card_use(
            self.player(P2),
            DUEL,
            (P3,),
            reason="test/generated-duel",
        )
        assert isinstance(execution, GeneratedCardUseExecution)
        CAPTURED.append(execution)


class _UnsupportedGenerator(General):
    id = "test.generated-use.unsupported-general"
    name = "generated-use-unsupported"
    faction = "test"
    max_health = 4

    unsupported = Skill("不可生成", id=GEN_UNSUPPORTED)

    @unsupported.active(offer="请求不支持的生成牌", when=lambda self: True)
    async def request_unsupported(self: BoundPlayer) -> None:
        await self.request_generated_card_use(
            self.player(P2),
            "无中生有",
            (P3,),
            reason="test/generated-insight-not-supported",
        )


def _active(rules: Any, player: PlayerId, skill: SkillId) -> UseActive:
    return next(
        action
        for action in generate_play_actions(rules, player).iter_actions()
        if isinstance(action, UseActive) and action.skill == skill
    )


def test_skill_can_cause_another_role_to_use_materialless_duel_through_shared_entry() -> None:
    CAPTURED.clear()
    runtime, rules, recorder, ids = _basic_runtime(
        {1: (), 2: ("杀",), 3: ("杀",)},
        seats=(1, 2, 3),
        triggers=_book(_GeneratedDuelCauser),
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, GEN_DUEL))
    enter_play(runtime, 1, 1)

    drive(runtime, execute_play_action(rules, P1, _active(rules, P1, GEN_DUEL)))

    assert len(CAPTURED) == 1
    execution = CAPTURED[0]
    assert isinstance(execution.outcome, GeneratedDuelUseOutcome)
    assert execution.use.user == P2
    assert execution.use.targets == (P3,)
    assert execution.use.logical.name == DUEL
    assert execution.use.logical.materials == ()
    assert execution.use.logical.generated_by == str(GEN_DUEL)
    assert execution.use.logical.virtual
    assert execution.outcome.status is TrickUseStatus.DAMAGED
    assert execution.outcome.user == P2
    assert execution.outcome.targets == (P3,)
    assert [(item.player, item.card) for item in execution.outcome.duel_slashes] == [
        (P3, ids[3][0]),
        (P2, ids[2][0]),
    ]
    assert execution.outcome.damage is not None
    assert execution.outcome.damage.hp_before == 4
    assert execution.outcome.damage.hp_after_resolution == 3
    assert len(execution.effects) == 1
    effect = execution.effects[0]
    assert (
        execution.outcome.damage is not None
        and execution.outcome.damage.dealt == 1
        and effect.target == P3
    )
    assert rules.context.card_uses.effect_status(effect) is CardEffectStatus.SETTLED
    assert not rules.context.card_uses.is_pending(effect)
    authorization = rules.context.card_uses.generated_use_authorization(execution.use.id)
    assert authorization.user == P2
    assert authorization.generated_by == str(GEN_DUEL)
    assert authorization.logical == execution.use.logical
    assert state.players[P3].health == 3
    assert state.players[P2].health == 4
    assert state.invariant_violations() == []
    assert rules.context.resolutions.stack == ()
    records = recorder.records
    events = [record for record in records if isinstance(record, EventRecord)]
    assert not any(
        event.timing == "card_committed" and event.payload.get("name") == DUEL for event in events
    )
    damage_after = next(event for event in events if event.timing == "damage.after")
    assert damage_after.actor == P2 and damage_after.targets == (P3,)
    assert damage_after.source_card is None
    assert damage_after.payload["source"] == int(P2)
    assert damage_after.payload["target"] == int(P3)
    assert damage_after.payload["card"] is None
    assert damage_after.payload["amount"] == 1
    invocations = [record for record in records if isinstance(record, InvocationRecord)]
    assert [record.skill for record in invocations] == [GEN_DUEL, GEN_DUEL, GEN_DUEL]
    assert [record.status for record in invocations] == ["committed", "started", "completed"]
    assert all(record.owner == P1 for record in invocations)
    assert invocations[-1].status == "completed"
    assert damage_after.invocation_id == invocations[0].invocation_id


def test_generated_card_use_requires_active_skill_provenance_and_materialless_shape() -> None:
    runtime, _rules, _recorder, _ids = _basic_runtime(
        {1: (), 2: ("杀",), 3: ()},
        seats=(1, 2, 3),
    )
    enter_play(runtime, 1, 1)
    base = RuleContext.wrap(runtime)
    with pytest.raises(RuleViolation, match="requires an active skill invocation"):
        base.use_card(
            UseCardRequest(
                user=P2,
                name=DUEL,
                targets=(P3,),
                generated_by="forged",
                reason="test/forged-generated-use",
            )
        )
    with pytest.raises(ValueError, match="cannot carry physical materials"):
        UseCardRequest(
            user=P2,
            name=DUEL,
            targets=(P3,),
            materials=(CardId(1),),
            generated_by="forged",
            reason="test/material-plus-generated",
        )
    with pytest.raises(ValueError, match="cannot reuse a committed card"):
        UseCardRequest(
            user=P2,
            name=DUEL,
            targets=(P3,),
            generated_by="forged",
            committed=cast(Any, object()),
            reason="test/committed-plus-generated",
        )


def test_public_author_path_rejects_unsupported_materialless_card_without_opening_use() -> None:
    runtime, rules, recorder, _ids = _basic_runtime(
        {1: (), 2: ("杀",), 3: ()},
        seats=(1, 2, 3),
        triggers=_book(_UnsupportedGenerator),
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, GEN_UNSUPPORTED))
    enter_play(runtime, 1, 1)
    records_before = len(recorder.records)
    state_before = state.snapshot()

    with pytest.raises(RuleViolation, match="does not support material-less generated use"):
        drive(
            runtime,
            execute_play_action(
                rules,
                P1,
                _active(rules, P1, GEN_UNSUPPORTED),
            ),
        )

    assert state.snapshot() == state_before
    assert state.invariant_violations() == []
    assert rules.context.resolutions.stack == ()
    new_records = recorder.records[records_before:]
    assert all(not isinstance(record, EventRecord) for record in new_records)
