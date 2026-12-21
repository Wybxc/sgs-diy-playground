from __future__ import annotations

from dataclasses import FrozenInstanceError
from typing import Any, cast

import pytest

from sgs.contracts.choice import Selection, pick
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.rules.authoring import (
    BoundAction,
    BoundPlayer,
    Damage,
    DamageOutcome,
    DamageTiming,
    DealDamage,
    DiscardHandCards,
    General,
    InvocationClosedError,
    PlayerRef,
    RuleViolation,
    trigger,
)
from sgs.rules.domain import RuleContext, SkillContext
from sgs.rules.domain.actions import Action
from sgs.rules.sdk import ContentRegistry, ExtensionPackage
from tests.helpers import ScriptedPolicy, build_runtime, drive

P1 = PlayerId(1)
P2 = PlayerId(2)


def pick_first(observation: Any, request: Any, view: Any) -> Selection:
    del observation, request
    if view.kind == "subset":
        return Selection("list", items=(pick(view.options[0].handle),))
    return pick(view.options[0].handle)


def test_pure_actions_have_value_equality_and_bound_actions_cannot_be_rebound() -> None:
    first = DealDamage(source=P1, target=P2, amount=2)
    same = DealDamage(source=P1, target=P2, amount=2)
    different = DealDamage(source=P1, target=P2, amount=3)
    assert first == same and first != different
    assert hash(first) == hash(same)
    field = "amount"
    with pytest.raises(FrozenInstanceError):
        setattr(first, field, 9)

    runtime, _rules, recorder = build_runtime(generals=("关羽", "张飞"))
    ctx_a = RuleContext.wrap(runtime)
    ctx_b = RuleContext.wrap(runtime)
    bound_a = first.bind(ctx_a)
    bound_b = first.bind(ctx_b)
    assert isinstance(bound_a, BoundAction) and isinstance(bound_b, BoundAction)
    assert bound_a.context is ctx_a and bound_b.context is ctx_b
    assert not isinstance(bound_a, Action)
    assert not hasattr(bound_a, "bind")
    with pytest.raises(AttributeError):
        cast(Any, bound_a).bind(ctx_b)
    assert recorder.records == []
    outcome = drive(runtime, bound_a)
    assert isinstance(outcome, DamageOutcome) and outcome.dealt == 2
    # Rebinding the original pure description is legitimate and independent.
    outcome_b = drive(runtime, bound_b)
    assert outcome_b.dealt == 2
    assert runtime.state.players[P2].health == 0


def test_player_ref_is_stable_while_bound_player_uses_current_invocation_and_scoped_text() -> None:
    skill = SkillId("test.author.probe")
    captured: list[BoundPlayer] = []
    actions: list[BoundAction[Any]] = []
    nested: list[DamageOutcome] = []

    class AuthorProbe(General):
        id = "test.author.probe_general"
        name = "author-probe"
        faction = "test"
        max_health = 4

        @trigger(skill, "author probe", DamageTiming.AFTER)
        async def probe(self: BoundPlayer, event: Damage) -> None:
            if event.target != self.id or event.source is None:
                return
            captured.append(self)
            assert self.id == ctx_owner and self.name == "author-probe"
            assert (self.hp, self.max_hp, self.alive, self.hand) == (3, 4, True, ())
            source = self.player(event.source)
            assert isinstance(source, BoundPlayer) and source.id == P1 and source.alive
            assert PlayerRef(self.id) == PlayerRef(P2)

            await self.commit_skill()
            strike = self.damage(source, 1)
            assert isinstance(strike, BoundAction) and isinstance(strike.action, DealDamage)
            assert not hasattr(strike, "bind")
            assert strike.describe().to_dict() == {
                "kind": "deal_damage",
                "parameters": {
                    "source": 2,
                    "target": 1,
                    "amount": 1,
                    "nature": "normal",
                    "source_skill": str(skill),
                },
            }
            actions.append(strike)
            nested.append(await strike)
            with pytest.raises(RuleViolation, match="expected a BoundPlayer or PlayerRef"):
                cast(Any, self.damage)(P1, 1)

            drawn = self.draw(2, message="探针摸两张牌")
            assert isinstance(drawn, BoundAction)
            actions.append(drawn)
            arrived = await drawn
            assert len(arrived) == 2 and self.hand == arrived

            discard = self.discard_hand(
                1,
                prompt="请选择要弃置的一张手牌",
                message="探针：弃置一张手牌",
                key="discard",
            )
            assert isinstance(discard, BoundAction)
            assert isinstance(discard.action, DiscardHandCards)
            assert discard.action.options_prompt == "请选择要弃置的一张手牌"
            assert discard.action.decision_reason == f"{skill}/discard"
            assert discard.action.reason == "探针：弃置一张手牌"
            assert discard.action.actor == P2
            assert discard.action.source_skill is None
            assert discard.describe().get("source_skill") == str(skill)
            actions.append(discard)
            chosen = await discard
            assert len(chosen) == 1 and len(self.hand) == 1

    class Other(General):
        id = "test.author.other"
        name = "author-other"
        faction = "test"
        max_health = 4

    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.author", version="1", generals=(Other, AuthorProbe)
        ),
        digest="f" * 64,
    )
    bundle = registry.resolve()
    ctx_owner = PlayerId(2)
    runtime, _rules, recorder = build_runtime(
        generals=("author-other", "author-probe"),
        bundle=bundle,
        policies={P1: ScriptedPolicy(pick_first), P2: ScriptedPolicy(pick_first)},
    )
    outcome = drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 1))
    assert outcome.dealt == 1
    assert len(captured) == 1 and len(actions) == 3 and len(nested) == 1
    assert nested[0].dealt == 1 and runtime.state.players[P1].health == 3
    assert runtime.state.players[P2].health == 3 and len(runtime.state.hand(P2)) == 1
    assert runtime.state.players[P1].health == 3

    decisions = [
        record
        for record in recorder.ordered()
        if isinstance(record, DecisionRecord) and record.player == P2
    ]
    assert len(decisions) == 1
    assert decisions[0].context == f"{skill}/discard"
    assert decisions[0].source_skill == skill and decisions[0].invocation_id is not None
    nested_damage = next(
        event
        for event in recorder.ordered()
        if isinstance(event, EventRecord)
        and event.timing == DamageTiming.AFTER
        and event.payload.get("source_skill") == str(skill)
    )
    assert nested_damage.source_skill == skill and nested_damage.actor == P2
    draws = [
        event
        for event in recorder.ordered()
        if isinstance(event, EventRecord) and event.timing == "cards_drawn"
    ]
    assert len(draws) == 1 and draws[0].source_skill == skill

    # PlayerRef stays a stable value. The permission-bearing proxy is expired.
    assert PlayerRef(P2) == PlayerRef(P2) and PlayerRef(P2) != PlayerRef(P1)
    assert hash(PlayerRef(P2)) == hash(PlayerRef(P2))
    with pytest.raises(ValueError, match="invalid player reference"):
        PlayerRef(cast(Any, True))
    actor = captured[0]
    snapshot, recorded = runtime.state.snapshot(), len(recorder.records)
    for read in (
        lambda: actor.name,
        lambda: actor.hp,
        lambda: actor.max_hp,
        lambda: actor.alive,
        lambda: actor.hand,
        lambda: actor.player(P1),
        lambda: actor.damage(PlayerRef(P1), 1),
        lambda: actor.judge(),
    ):
        with pytest.raises(InvocationClosedError, match="has ended"):
            read()
    with pytest.raises(InvocationClosedError, match="has ended"):
        drive(runtime, actions[0].execute())
    with pytest.raises(InvocationClosedError, match="has ended"):
        drive(runtime, actor.confirm("探针：作用域结束后确认"))
    # Even explicitly binding the pure description against the retained closed
    # context cannot revive permission.
    assert isinstance(actor._context, SkillContext)
    revived = actions[0].action.bind(actor._context)
    with pytest.raises(InvocationClosedError, match="has ended"):
        drive(runtime, revived)
    assert runtime.state.snapshot() == snapshot and len(recorder.records) == recorded


def test_bound_action_cannot_be_offered_in_another_scope() -> None:
    runtime, _rules, recorder = build_runtime(generals=("关羽", "张飞"))
    ctx_a = RuleContext.wrap(runtime)
    ctx_b = RuleContext.wrap(runtime)
    action = ctx_a.damage(P1, P2, 1)
    snapshot, recorded = runtime.state.snapshot(), len(recorder.records)
    with pytest.raises(RuleViolation, match="another execution scope"):
        drive(runtime, ctx_b.choose_one(P1, "probe", option_for(action)))
    assert runtime.state.snapshot() == snapshot and len(recorder.records) == recorded


def option_for(action: BoundAction[Any]) -> Any:
    from sgs.rules.authoring import option

    return option("probe", action)
