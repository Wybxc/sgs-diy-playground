"""Typed target-legality contributions on the real production card-use path."""

from __future__ import annotations

from typing import Any

import pytest

from generals.diao_chan import LIJIAN, DiaoChan
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardUseId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import EventRecord
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.authoring import (
    BoundPlayer,
    General,
    RuleViolation,
    Skill,
    TargetQuery,
    TargetRuleModifier,
    TargetRuleOp,
)
from sgs.rules.domain import (
    RuleEffectEvent,
    RuleEffectUntil,
    TargetContribution,
    build_target_query,
    evaluate_target_rules,
)
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.actions import (
    UseActive,
    execute_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.tricks import DUEL
from sgs.rules.standard_military.usage import UseCardRequest, plan_card_use, use_card
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
WARDED = SkillId("test.target-rules.empty-hand")
GEN_DUEL_PROBE = SkillId("test.target-rules.generated-duel")


def _book(*generals: type[General]) -> RuleBook:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.target-rules",
            version="1",
            generals=generals,
        ),
        digest="7" * 64,
    )
    return RuleBook(registry.resolve())


class EmptyHandTargetRestriction(General):
    """Synthetic author program mirroring the 空城 target prohibition."""

    id = "test.target-rules.empty-hand-general"
    name = "空手禁标探针"
    faction = "test"
    max_health = 4

    empty_hand = Skill(
        "空手禁标",
        id=WARDED,
        description="若你没有手牌，你不是【杀】和【决斗】的合法目标。",
    )

    @empty_hand.target_rule(
        layer=10,
        priority=0,
        effect=TargetRuleOp.FORBID,
        reason="空手目标不可成为杀或决斗的目标",
    )
    def restrict(self: BoundPlayer, query: TargetQuery) -> bool:
        return bool(
            query.target.id == self.id
            and query.target.hand_count == 0
            and query.name in {"杀", "火杀", "雷杀", "决斗"}
        )


class GeneratedDuelProbe(General):
    """Synthetic skill that directly requests a material-less Duel."""

    id = "test.target-rules.generated-duel-probe"
    name = "生成决斗探针"
    faction = "test"
    max_health = 4

    cause = Skill("生成决斗", id=GEN_DUEL_PROBE)

    @cause.active(offer="令座位2对座位3使用无实体牌【决斗】", when=lambda self: True)
    async def cause_duel(self: BoundPlayer) -> None:
        await self.request_generated_card_use(
            self.player(P2),
            DUEL,
            (P3,),
            reason="test/target-rule-generated-duel",
        )


def _runtime(
    hands: dict[int, tuple[str, ...]],
    *,
    seats: tuple[int, ...] = (1, 2, 3),
    generals: tuple[type[General], ...] = (EmptyHandTargetRestriction,),
    policies: dict[PlayerId, ScriptedPolicy] | None = None,
) -> tuple[Any, Any, Any, dict[int, list[Any]]]:
    return _basic_runtime(
        hands,
        seats=seats,
        policies=policies,
        triggers=_book(*generals),
    )


def _query(
    state: Any,
    *,
    source: PlayerId,
    target: PlayerId,
    name: str,
    card_use: CardUseId | None = None,
) -> Any:
    return build_target_query(
        state,
        source=source,
        target=target,
        name=name,
        card_use=card_use,
    )


def test_target_contribution_order_is_deterministic_and_denial_wins() -> None:
    permit = TargetContribution(
        source="skill:test/permit#instance:2",
        op=TargetRuleOp.PERMIT,
        layer=1,
        priority=0,
        seat=2,
        instance=2,
    )
    forbid = TargetContribution(
        source="skill:test/forbid#instance:3",
        op=TargetRuleOp.FORBID,
        layer=1,
        priority=0,
        seat=1,
        instance=3,
    )

    forward = evaluate_target_rules((permit, forbid))
    reversed_result = evaluate_target_rules((forbid, permit))

    assert forward == reversed_result
    assert not forward.allowed
    assert forward.contributions == (forbid, permit)
    assert forward.last_contribution == permit


def test_static_and_temporary_target_rules_follow_grant_effect_lifecycle() -> None:
    runtime, rules, recorder, _ids = _runtime({1: (), 2: ()}, seats=(1, 2))
    state = runtime.state
    state.players[P2].skills.append(SkillGrant(1, WARDED))
    state_before = state.snapshot()
    records_before = len(recorder.records)

    denied = rules.context.queries.can_target(_query(state, source=P1, target=P2, name="杀"))
    assert not denied.allowed
    assert denied.contributions[0].source == (f"skill:{WARDED}#instance:1#target_rule:0")
    assert denied.contributions[0].reason == "空手目标不可成为杀或决斗的目标"
    assert state.snapshot() == state_before
    assert len(recorder.records) == records_before

    allowed_with_hand = rules.context.queries.can_target(
        _query(state, source=P1, target=P2, name="决斗")
    )
    assert not allowed_with_hand.allowed
    hand_card = state.cards_in(ZoneRef(ZoneKind.DECK))[0]
    state.move_cards((hand_card,), ZoneRef(ZoneKind.HAND, P2))
    assert rules.context.queries.can_target(
        _query(state, source=P1, target=P2, name="决斗")
    ).allowed
    state.move_cards((hand_card,), ZoneRef(ZoneKind.DISCARD))

    state.players[P2].skills.clear()
    assert rules.context.queries.can_target(_query(state, source=P1, target=P2, name="杀")).allowed

    drive(
        runtime,
        rules.context.apply_rule_effect(
            source="test.target-rules/temporary",
            subject=P2,
            modifier=TargetRuleModifier(
                TargetRuleOp.FORBID,
                when=lambda query: query.name == "火攻" and query.target.hand_count == 0,
                layer=20,
                priority=0,
                reason="临时禁止空手目标成为火攻目标",
            ),
            correlation_use=CardUseId(9),
            until=RuleEffectUntil("test.target-rules/end", subject=P2),
        ),
    )
    correlated = rules.context.queries.can_target(
        _query(state, source=P1, target=P2, name="火攻", card_use=CardUseId(9))
    )
    assert not correlated.allowed
    assert correlated.contributions[0].source.startswith("rule_effect:1:")
    assert rules.context.queries.can_target(
        _query(state, source=P1, target=P2, name="火攻", card_use=CardUseId(10))
    ).allowed

    drive(
        runtime,
        rules.context.signal_rule_event(RuleEffectEvent("test.target-rules/end", subject=P2)),
    )
    assert rules.context.queries.can_target(
        _query(state, source=P1, target=P2, name="火攻", card_use=CardUseId(9))
    ).allowed


def test_slash_and_duel_filter_and_revalidate_prohibited_targets() -> None:
    runtime, rules, recorder, ids = _runtime({1: ("杀", "决斗"), 2: ()}, seats=(1, 2))
    state = runtime.state
    state.players[P2].skills.append(SkillGrant(1, WARDED))
    enter_play(runtime, 1, 1)
    slash, duel = ids[1]

    assert not [
        action
        for action in generate_play_actions(rules, P1).iter_actions()
        if isinstance(action, UseCardRequest)
    ]
    records_before = len(recorder.records)
    for name, card in (("杀", slash), ("决斗", duel)):
        request = UseCardRequest(
            user=P1,
            name=name,
            materials=(card,),
            targets=(P2,),
            reason=f"test/target-rule/{name}",
        )
        with pytest.raises(RuleViolation, match="prohibited by a live target rule"):
            drive(runtime, use_card(rules, request))
    assert state.hand(P1) == (slash, duel)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert rules.context.resolutions.stack == ()
    assert all(not isinstance(record, EventRecord) for record in recorder.records[records_before:])

    held = state.cards_in(ZoneRef(ZoneKind.DECK))[0]
    state.move_cards((held,), ZoneRef(ZoneKind.HAND, P2))
    duel_request = UseCardRequest(
        user=P1,
        name="决斗",
        materials=(duel,),
        targets=(P2,),
        reason="test/target-rule/duel-revalidation",
    )
    assert plan_card_use(rules, duel_request) is not None
    state.move_cards((held,), ZoneRef(ZoneKind.DISCARD))
    with pytest.raises(RuleViolation, match="prohibited by a live target rule"):
        drive(runtime, use_card(rules, duel_request))
    assert duel in state.hand(P1)
    assert state.hand(P2) == ()
    assert rules.context.resolutions.stack == ()


def test_generated_duel_request_rechecks_target_rule_before_opening_use() -> None:
    runtime, rules, recorder, _ids = _runtime(
        {1: (), 2: (), 3: ()},
        generals=(EmptyHandTargetRestriction, GeneratedDuelProbe),
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, GEN_DUEL_PROBE))
    state.players[P3].skills.append(SkillGrant(1, WARDED))
    enter_play(runtime, 1, 1)
    action = next(
        action
        for action in generate_play_actions(rules, P1).iter_actions()
        if isinstance(action, UseActive) and action.skill == GEN_DUEL_PROBE
    )
    records_before = len(recorder.records)

    with pytest.raises(RuleViolation, match="prohibited by a live target rule"):
        drive(runtime, execute_play_action(rules, P1, action))

    assert state.players[P3].health == 4
    assert state.players[P2].health == 4
    assert rules.context.resolutions.stack == ()
    new_events = [
        record for record in recorder.records[records_before:] if isinstance(record, EventRecord)
    ]
    assert not any(event.timing == "card_committed" for event in new_events)


def _pick(choice: ChoiceView) -> Selection:
    if choice.kind == "subset":
        return Selection("list", items=(pick(choice.options[0].handle),))
    if choice.kind == "optional":
        child = choice.children[0]
        assert child.kind == "options"
        return Selection("some", items=(pick(child.options[0].handle),))
    return pick(choice.options[0].handle)


def _lijian_actions(rules: Any, player: PlayerId = P1) -> tuple[UseActive, ...]:
    return tuple(
        action
        for action in generate_play_actions(rules, player).iter_actions()
        if isinstance(action, UseActive) and action.skill == LIJIAN
    )


def test_lijian_excludes_prohibited_b_but_allows_empty_hand_owner_as_a() -> None:
    observed: dict[str, tuple[str, ...]] = {}

    def chooser(
        _observation: Observation, request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        if request.context.reason in ("standard.lijian/actor", "standard.lijian/target"):
            assert choice.kind in ("options", "subset")
            observed[request.context.reason] = tuple(option.label for option in choice.options)
        return _pick(choice)

    runtime, rules, recorder, ids = _runtime(
        {1: ("闪",), 2: ("桃",), 3: ()},
        generals=(DiaoChan, EmptyHandTargetRestriction),
        policies={P1: ScriptedPolicy(chooser)},
    )
    state = runtime.state
    state.players[P1].gender = "female"
    state.players[P2].gender = "male"
    state.players[P3].gender = "male"
    state.players[P1].skills.append(SkillGrant(1, LIJIAN))
    state.players[P3].skills.append(SkillGrant(1, WARDED))
    enter_play(runtime, 1, 1)

    actions = _lijian_actions(rules)
    assert len(actions) == 1
    drive(runtime, execute_play_action(rules, P1, actions[0]))

    assert observed == {
        "standard.lijian/actor": ("seat-3",),
        "standard.lijian/target": ("seat-2",),
    }
    assert state.hand(P1) == ()
    assert state.players[P2].health == 3
    assert state.players[P3].health == 4
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD))[0] == ids[1][0]
    generated = [
        event
        for event in recorder.records
        if isinstance(event, EventRecord)
        and event.timing == "card_committed"
        and event.payload.get("name") == DUEL
    ]
    assert generated == []


def test_lijian_offer_and_pairs_react_to_target_rule_grants_and_revocations() -> None:
    runtime, rules, _recorder, _ids = _runtime(
        {1: ("闪",), 2: (), 3: ()},
        generals=(DiaoChan, EmptyHandTargetRestriction),
    )
    state = runtime.state
    state.players[P1].gender = "female"
    state.players[P2].gender = "male"
    state.players[P3].gender = "male"
    state.players[P1].skills.append(SkillGrant(1, LIJIAN))
    state.players[P2].skills.append(SkillGrant(1, WARDED))
    state.players[P3].skills.append(SkillGrant(1, WARDED))
    enter_play(runtime, 1, 1)

    assert _lijian_actions(rules) == ()
    state.players[P3].skills.clear()
    assert len(_lijian_actions(rules)) == 1

    drive(
        runtime,
        rules.context.apply_rule_effect(
            source="test.target-rules/lijian-b",
            subject=P2,
            modifier=TargetRuleModifier(
                TargetRuleOp.FORBID,
                when=lambda query: query.name == DUEL,
                layer=5,
                reason="临时禁止座位2成为决斗目标",
            ),
        ),
    )
    assert _lijian_actions(rules) == ()
