"""Production tests for typed, source-attributed response permission queries."""

from __future__ import annotations

from typing import Any

from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import DecisionRecord
from sgs.engine.state import SkillGrant
from sgs.rules.authoring import (
    PHASE_END,
    BoundPlayer,
    General,
    OncePerTurn,
    ResponseRuleModifier,
    ResponseRuleOp,
    RuleEffectUntil,
    Skill,
)
from sgs.rules.domain import (
    CardOperation,
    PublicActorState,
    ResponseContribution,
    ResponsePurpose,
    ResponseQuery,
    evaluate_response_rules,
    rule_effect_ledger,
)
from sgs.rules.sdk import ContentBundle, ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.actions import (
    UseActive,
    execute_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.basic import EVADE, SLASH, BasicCardRules, BasicUseStatus
from sgs.rules.standard_military.delayed import INDULGENCE
from sgs.rules.standard_military.loop import run_game
from sgs.rules.standard_military.tricks import ARCHERY, NULLIFY, TrickCardRules
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime
from tests.test_standard_military_delayed_tricks import _enter_judge

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)

GATE_SKILL = SkillId("test.response.gate")
OVERBEAR_SKILL = SkillId("test.response.overbear")
PERMIT_SKILL = SkillId("test.response.permit")


def _bundle(*classes: type[General]) -> ContentBundle:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.response-rules",
            version="1",
            generals=classes,
        ),
        digest="8" * 64,
    )
    return registry.resolve()


def _custom_runtime(
    classes: tuple[type[General], ...],
    hands: dict[int, tuple[str, ...]],
    *,
    seats: tuple[int, ...] = (1, 2),
):
    runtime, _rules, recorder, ids = _runtime(hands, seats=seats)
    runtime.triggers = RuleBook(_bundle(*classes))
    return runtime, recorder, ids


def _grant(runtime: Any, player: PlayerId, skill: SkillId, instance: int = 1) -> None:
    runtime.state.players[player].skills.append(SkillGrant(instance, skill))


def _active_action(rules: BasicCardRules, player: PlayerId, skill: SkillId) -> UseActive:
    space = generate_play_actions(rules, player)
    matches = [
        action
        for action in space.iter_actions()
        if isinstance(action, UseActive) and action.skill == skill
    ]
    assert len(matches) == 1
    return matches[0]


class _GateGeneral(General):
    id = "test.response.gate-general"
    name = "gate-general"
    faction = "test"
    max_health = 4

    gate = Skill("响应禁制", id=GATE_SKILL)

    @gate.response_rule(
        layer=5,
        effect=ResponseRuleOp.FORBID,
        reason="测试：P2不能响应来自P1的闪请求",
    )
    def forbid_p2(self: BoundPlayer, query: ResponseQuery) -> bool:
        return (
            query.purpose is ResponsePurpose.EVADE
            and query.source is not None
            and query.source.id == P1
            and query.responder.id == P2
        )


def test_static_response_rule_blocks_one_responder_while_another_can_answer() -> None:
    runtime, recorder, ids = _custom_runtime(
        (_GateGeneral,),
        {1: (ARCHERY,), 2: (EVADE,), 3: (EVADE,)},
        seats=(1, 2, 3),
    )
    _grant(runtime, P1, GATE_SKILL)
    rules = TrickCardRules(runtime)
    enter_play(runtime, 1, 1)
    archery = ids[1][0]
    p2_health = runtime.state.players[P2].health
    p3_health = runtime.state.players[P3].health

    outcome = drive(runtime, rules.use_archery(P1, archery))

    assert outcome.effects
    assert runtime.state.players[P2].health == p2_health - 1
    assert runtime.state.players[P3].health == p3_health
    assert runtime.state.hand(P3) == ()
    response_decisions = [
        record
        for record in recorder.records
        if isinstance(record, DecisionRecord)
        and record.context == "standard_military.tricks/archery_evade"
    ]
    assert [record.player for record in response_decisions] == [P3]
    assert response_decisions[0].accepted


class _OverbearGeneral(General):
    id = "test.response.overbear-general"
    name = "overbear-general"
    faction = "test"
    max_health = 4

    overbear = Skill("僭极", id=OVERBEAR_SKILL)

    @overbear.active(
        offer="僭极：体力上限高于你的角色不能响应你的【杀】",
        when=lambda self: self.is_play_phase(),
        limit=OncePerTurn(),
    )
    async def overbear_now(self: BoundPlayer) -> None:
        await self.apply_rule_effect(
            ResponseRuleModifier(
                op=ResponseRuleOp.FORBID,
                when=lambda query: (
                    query.purpose is ResponsePurpose.EVADE
                    and query.source is not None
                    and query.responder.max_health > query.source.max_health
                ),
                layer=10,
                priority=0,
                reason="僭极：体力上限压制",
            ),
            until=RuleEffectUntil(PHASE_END.timing, subject=self.id),
        )


class _PermitGeneral(General):
    id = "test.response.permit-general"
    name = "permit-general"
    faction = "test"
    max_health = 4

    permit = Skill("许可响应", id=PERMIT_SKILL)

    @permit.response_rule(
        layer=20,
        priority=0,
        effect=ResponseRuleOp.PERMIT,
        reason="测试：更高层许可覆盖压制",
    )
    def permit_p2(self: BoundPlayer, query: ResponseQuery) -> bool:
        return query.purpose is ResponsePurpose.EVADE and query.responder.id == P2


def test_temporary_response_rule_is_independent_of_grant_and_revoked_at_phase_end() -> None:
    runtime, _recorder, ids = _custom_runtime(
        (_OverbearGeneral,),
        {1: (SLASH,), 2: (EVADE,)},
    )
    _grant(runtime, P1, OVERBEAR_SKILL)
    runtime.state.players[P1].max_health = 3
    runtime.state.players[P1].health = 3
    rules = BasicCardRules(runtime)
    slash_card = ids[1][0]
    enter_play(runtime, 1, 1)
    ledger = rule_effect_ledger(runtime)

    drive(runtime, execute_play_action(rules, P1, _active_action(rules, P1, OVERBEAR_SKILL)))
    [effect] = ledger.active
    assert str(effect.source).startswith(f"skill:{OVERBEAR_SKILL}")

    # Removing the originating grant does not undo an effect already produced.
    runtime.revoke_skill(P1, 1, reason="test: source revoked")
    assert ledger.is_active(effect)

    outcome = drive(runtime, rules.use_slash(P1, slash_card, P2))
    assert outcome.status is BasicUseStatus.DAMAGED
    assert runtime.state.players[P2].health == 3

    # The real production loop signals phase.end after dispatching the event.
    loop = drive(runtime, run_game(runtime, max_phases=1, max_actions=1))
    assert loop.stop_reason == "max_phases"
    assert not ledger.is_active(effect)
    assert ledger.active == ()


def test_denial_outranks_higher_layer_permit_contribution() -> None:
    runtime, recorder, _ids = _custom_runtime(
        (_OverbearGeneral, _PermitGeneral),
        {1: (SLASH,), 2: (EVADE,)},
    )
    _grant(runtime, P1, OVERBEAR_SKILL, instance=1)
    _grant(runtime, P1, PERMIT_SKILL, instance=2)
    runtime.state.players[P1].max_health = 3
    runtime.state.players[P1].health = 3
    rules = BasicCardRules(runtime)
    enter_play(runtime, 1, 1)
    drive(runtime, execute_play_action(rules, P1, _active_action(rules, P1, OVERBEAR_SKILL)))

    state = runtime.state
    query = ResponseQuery(
        responder=PublicActorState(
            P2, state.players[P2].health, state.players[P2].max_health, True
        ),
        source=PublicActorState(P1, state.players[P1].health, state.players[P1].max_health, True),
        target=PublicActorState(P2, state.players[P2].health, state.players[P2].max_health, True),
        purpose=ResponsePurpose.EVADE,
        operation=CardOperation.PLAY,
        names=frozenset({EVADE}),
    )
    before = state.snapshot()
    records_before = len(recorder.records)
    result = rules.context.queries.can_respond(query)

    assert not result.allowed
    assert [item.source.split(":", 1)[0] for item in result.contributions] == [
        "rule_effect",
        "skill",
    ]
    assert result.contributions[0].op is ResponseRuleOp.FORBID
    assert result.contributions[1].op is ResponseRuleOp.PERMIT
    assert state.snapshot() == before and len(recorder.records) == records_before


CONTEXT_SKILL = SkillId("test.response.context")


class _ContextGeneral(General):
    id = "test.response.context-general"
    name = "context-general"
    faction = "test"
    max_health = 4

    context = Skill("响应上下文", id=CONTEXT_SKILL)

    @context.response_rule(
        layer=5,
        effect=ResponseRuleOp.FORBID,
        reason="测试：仅禁止 P2 无懈 P3 的当前锦囊效果",
    )
    def forbid_p2_nullify(self: BoundPlayer, query: ResponseQuery) -> bool:
        return (
            query.responder.id == P2
            and query.source is not None
            and query.source.id == P3
            and query.target is None
            and query.purpose is ResponsePurpose.NULLIFY
            and query.operation is CardOperation.USE
            and query.names == frozenset({NULLIFY})
            and query.card_use is not None
            and query.card_effect is not None
            and query.source_skill is None
            and query.source_instance is None
        )


def test_production_response_query_carries_use_effect_source_and_purpose_context() -> None:
    runtime, recorder, ids = _custom_runtime(
        (_ContextGeneral,),
        {1: (), 2: (NULLIFY,), 3: (ARCHERY,)},
        seats=(1, 2, 3),
    )
    _grant(runtime, P1, CONTEXT_SKILL, instance=1)
    rules = TrickCardRules(runtime)
    enter_play(runtime, 3, 1)

    outcome = drive(runtime, rules.use_archery(P3, ids[3][0]))

    assert outcome.user == P3
    assert runtime.state.hand(P2) == (ids[2][0],)
    assert runtime.state.players[P2].health == 3
    assert not [
        record
        for record in recorder.records
        if isinstance(record, DecisionRecord)
        and record.player == P2
        and record.context == "standard_military.tricks/nullify"
    ]


def test_response_rule_cannot_treat_delayed_placement_as_a_current_p3_use() -> None:
    runtime, recorder, ids = _custom_runtime(
        (_ContextGeneral,),
        {1: (), 2: (NULLIFY,), 3: (INDULGENCE,)},
        seats=(1, 2, 3),
    )
    _grant(runtime, P1, CONTEXT_SKILL)
    enter_play(runtime, 3, 1)
    placement = drive(runtime, TrickCardRules(runtime).use_indulgence(P3, ids[3][0], P2))
    assert placement.placed and placement.use.user == P3
    assert not any(isinstance(r, DecisionRecord) for r in recorder.records)
    _scheduler, phases = _enter_judge(runtime, P2, order=(P2, P3, P1))
    [result] = drive(runtime, phases.resolve_judge_phase(P2)).resolutions
    # The same restriction which stops responses to P3's Archery must
    # allow the userless effect, even with a known P3 placement.
    assert result.nullified and result.judgment is None
    assert result.nullifications[0].user == P2
    assert runtime.state.hand(P2) == ()
    [decision] = [r for r in recorder.records if isinstance(r, DecisionRecord)]
    assert decision.context == "standard_military.tricks/nullify" and decision.player == P2


def test_response_contribution_order_is_deterministic_and_denial_outranks_affirmation() -> None:
    first = ResponseContribution(
        source="rule_effect:1:test/a",
        op=ResponseRuleOp.PERMIT,
        layer=1,
        priority=0,
        seat=2,
        instance=0,
    )
    second = ResponseContribution(
        source="skill:test/b#instance:3",
        op=ResponseRuleOp.FORBID,
        layer=1,
        priority=0,
        seat=1,
        instance=3,
    )

    forward = evaluate_response_rules((first, second))
    reversed_result = evaluate_response_rules((second, first))

    assert forward == reversed_result
    assert not forward.allowed
    assert forward.contributions == (second, first)
    assert forward.last_contribution == first
