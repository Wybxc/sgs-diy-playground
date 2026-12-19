"""Rule effects bound to one CardUseId stay isolated from same-grant uses."""

from __future__ import annotations

from sgs.contracts.ids import CapabilityGrantId, CardUseId, PlayerId, SkillId
from sgs.rules.authoring import (
    ResponsePurpose,
    ResponseRuleModifier,
    ResponseRuleOp,
)
from sgs.rules.domain import (
    CardOperation,
    PublicActorState,
    evaluate_response_rules,
    rule_effect_ledger,
)
from sgs.rules.domain import ResponseQuery as DomainResponseQuery
from sgs.rules.domain import ResponseRuleOp as DomainResponseRuleOp
from tests.helpers import drive
from tests.test_standard_military_basic_rules import _runtime

P1, P2 = PlayerId(1), PlayerId(2)
SKILL = SkillId("test.use_bound.skill")


def _query_for_use(use_id: int) -> DomainResponseQuery:
    actor = PublicActorState(P1, 4, 4, True)
    responder = PublicActorState(P2, 4, 4, True)
    return DomainResponseQuery(
        responder=responder,
        source=actor,
        target=responder,
        purpose=ResponsePurpose.EVADE,
        operation=CardOperation.PLAY,
        names=frozenset({"闪"}),
        card_use=CardUseId(use_id),
        card_effect=None,
        source_skill=SKILL,
        source_instance=1,
    )


def test_correlated_response_effect_does_not_apply_to_nested_same_grant_use() -> None:
    runtime, rules, _recorder, _ids = _runtime({}, seats=(1, 2))
    ledger = rule_effect_ledger(runtime)
    owner = P1
    effect = drive(
        runtime,
        rules.context.apply_rule_effect(
            source=f"skill:{SKILL}#instance:1@invocation:1@use:1",
            subject=P1,
            modifier=ResponseRuleModifier(
                op=ResponseRuleOp.FORBID,
                when=lambda query: (
                    query.purpose is ResponsePurpose.EVADE
                    and query.source is not None
                    and query.source.id == owner
                    and query.responder.id != owner
                ),
                layer=30,
                reason="外层单次用牌响应封禁",
            ),
            correlation_use=CardUseId(1),
        ),
    )

    outer = rules.context.queries.can_respond(_query_for_use(1))
    nested = rules.context.queries.can_respond(_query_for_use(2))

    assert not outer.allowed
    assert outer.last_contribution is not None
    assert outer.last_contribution.op is DomainResponseRuleOp.FORBID
    assert nested.allowed
    assert nested.contributions == ()
    assert ledger.is_active(effect)
    drive(runtime, rules.context.revoke_rule_effect(effect))
    assert ledger.active == ()


def test_exact_effect_correlation_filters_queries_without_side_effects() -> None:
    runtime, _rules, _recorder, _ids = _runtime({}, seats=(1, 2))
    ledger = rule_effect_ledger(runtime)
    effect = ledger.apply(
        source=CapabilityGrantId("test/correlation"),
        subject=P1,
        modifier=ResponseRuleModifier(
            op=ResponseRuleOp.FORBID,
            when=lambda _query: True,
            layer=1,
        ),
        correlation_use=CardUseId(7),
    )
    state_before = runtime.state.snapshot()
    outer = evaluate_response_rules(ledger.response_contributions(runtime.state, _query_for_use(7)))
    nested = evaluate_response_rules(
        ledger.response_contributions(runtime.state, _query_for_use(8))
    )

    assert not outer.allowed
    assert nested.allowed and nested.contributions == ()
    assert runtime.state.snapshot() == state_before
    assert ledger.is_active(effect)
