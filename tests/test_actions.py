from __future__ import annotations

import json
from typing import Any, cast

import pytest

from sgs.contracts.action import ActionView
from sgs.contracts.choice import ChoiceView, OptionView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.authoring import (
    BoundAction,
    BoundPlayer,
    DamageEditor,
    DamageNature,
    DamageTiming,
    DealDamage,
    DiscardHandCards,
    General,
    RuleViolation,
    option,
    trigger,
)
from sgs.rules.domain import RuleContext
from sgs.rules.domain.actions import Action
from sgs.rules.fixture.cards import fixture_deck
from sgs.rules.outcome import GameDraw
from sgs.rules.sdk import ContentBundle, ContentRegistry, ExtensionPackage
from sgs.trace.serde import option_from_dict, option_to_dict, record_from_dict, record_to_dict
from tests.helpers import ScriptedPolicy, build_runtime, drive

P1 = PlayerId(1)
P2 = PlayerId(2)


def test_damage_action_is_lazy_reusable_immutable_and_describes_safe_intent() -> None:
    runtime, _rules, recorder = build_runtime(generals=("关羽", "张飞"))
    ctx = RuleContext.wrap(runtime)
    before = runtime.state.snapshot()
    action = DealDamage(
        source=P1,
        target=P2,
        amount=2,
        nature=DamageNature.FIRE,
        card=CardId(1),
        source_skill=SkillId("test.fire"),
    )
    assert isinstance(action, DealDamage) and not isinstance(action, BoundAction)
    assert runtime.state.snapshot() == before and recorder.records == []
    view = action.describe()
    assert view == ActionView(
        "deal_damage",
        (
            ("source", 1),
            ("target", 2),
            ("amount", 2),
            ("nature", "fire"),
            ("source_skill", "test.fire"),
        ),
    )
    # A physical card id could identify a hidden hand card and is not exposed.
    assert view.get("card", "absent") == "absent"
    assert "1" not in {name for name, _value in view.parameters if name == "card"}

    bound = action.bind(ctx)
    assert isinstance(bound, BoundAction) and bound.action is action and bound.bound
    assert runtime.state.snapshot() == before and recorder.records == []
    assert bound.available()
    assert runtime.state.snapshot() == before and recorder.records == []
    with pytest.raises(AttributeError):
        field = "amount"
        setattr(bound.action, field, 3)
    outcome = drive(runtime, bound)
    assert outcome.dealt == 2 and outcome.nature is DamageNature.FIRE
    assert runtime.state.players[P2].health == 2
    # Actions are reusable descriptions; each execution validates and settles again.
    second = drive(runtime, bound.execute())
    assert second.dealt == 2 and runtime.state.players[P2].health == 0
    after_events = [
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == "damage.after"
    ]
    assert len(after_events) == 2 and all(
        event.source_skill == "test.fire" for event in after_events
    )


def test_action_availability_is_pure_and_execution_revalidates_state() -> None:
    runtime, _rules, recorder = build_runtime(generals=("关羽", "张飞"))
    ctx = RuleContext.wrap(runtime)
    invalid = DealDamage(source=P1, target=P2, amount=-1)
    assert not invalid.available(ctx)
    with pytest.raises(RuleViolation, match="invalid damage amount"):
        drive(runtime, invalid.execute(ctx))
    action = ctx.damage(P1, P2, 2)
    assert action.available()
    recorded = len(recorder.records)
    runtime.set_alive(P2, False, reason="probe outside action")
    after_external = len(recorder.records)
    assert not action.available()
    snapshot = runtime.state.snapshot()
    with pytest.raises(RuleViolation, match="dead player"):
        drive(runtime, action)
    assert runtime.state.snapshot() == snapshot and len(recorder.records) == after_external
    assert after_external > recorded
    assert isinstance(action, BoundAction)
    with pytest.raises(AttributeError):
        cast(Any, action).bind(RuleContext.wrap(runtime))  # a bound scope is never rebound
    with pytest.raises(RuleViolation, match="needs a RuleContext"):
        drive(runtime, DealDamage(source=P1, target=P2, amount=1).execute())


def test_discard_action_lazy_availability_and_description() -> None:
    runtime, _rules, recorder = build_runtime(
        generals=("关羽", "张飞"), cards=fixture_deck()[:8], hands={2: (1, 2, 3)}
    )
    ctx = RuleContext.wrap(runtime)
    action = ctx.discard_hand_cards(
        P2,
        count=(1, 2),
        prompt="probe discard",
        options_prompt="probe options",
        reason="probe move",
        decision_reason="probe_choice",
    )
    assert isinstance(action, BoundAction) and isinstance(action.action, DiscardHandCards)
    assert isinstance(action.action, Action) and action.bound and action.available()
    assert recorder.records == []
    assert action.describe() == ActionView(
        "discard_cards",
        (
            ("player", 2),
            ("zone", "hand"),
            ("min_count", 1),
            ("max_count", 2),
            ("source_skill", None),
        ),
    )
    too_many = ctx.discard_hand_cards(P2, count=4, prompt="invalid", reason="invalid")
    assert not too_many.available()
    snapshot = runtime.state.snapshot()
    with pytest.raises(RuleViolation, match="cannot discard"):
        drive(runtime, too_many)
    assert runtime.state.snapshot() == snapshot and recorder.records == []


def test_choose_one_filters_actions_intersects_private_values_and_traces_public_views() -> None:
    observed: list[ChoiceView] = []

    def choose_discard(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        del observation
        assert request.context.reason == "probe_choose_one"
        observed.append(view)
        discard = [option for option in view.options if option.label == "弃置一张手牌"]
        assert len(discard) == 1
        return pick(discard[0].handle)

    def choose_card(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        del observation
        assert request.context.reason == "probe_inner" and view.kind == "subset"
        return Selection("list", items=(pick(view.options[0].handle),))

    runtime, _rules, recorder = build_runtime(
        generals=("张飞", "关羽"),
        cards=fixture_deck()[:8],
        hands={2: (1, 2)},
        policies={P1: ScriptedPolicy(choose_discard), P2: ScriptedPolicy(choose_card)},
    )
    ctx = RuleContext.wrap(runtime)
    unavailable = ctx.discard_hand_cards(P2, count=3, prompt="cannot", reason="probe unavailable")
    damage = DealDamage(source=P1, target=P2, amount=1)
    discard = ctx.discard_hand_cards(
        P2, count=1, prompt="select discard", reason="probe discard", decision_reason="probe_inner"
    )
    assert isinstance(discard, BoundAction) and isinstance(discard.action, DiscardHandCards)
    chosen = drive(
        runtime,
        ctx.choose_one(
            P1,
            "请选择一项",
            option("弃置三张手牌", unavailable, detail="invalid"),
            option("造成一点伤害", damage),
            option("弃置一张手牌", discard, detail="one"),
            reason="probe_choose_one",
            source_skill=SkillId("test.choice_skill"),
        ),
    )
    assert isinstance(chosen, tuple) and len(chosen) == 1
    assert runtime.state.cards_in(ZoneRef(ZoneKind.DISCARD)) == chosen
    assert runtime.state.players[P2].health == 4
    assert len(observed) == 1 and observed[0].prompt == "请选择一项"
    # Unavailable option never reached policy. Remaining labels are author-visible;
    # action fields come from structured ActionView, independent of the label text.
    assert [item.label for item in observed[0].options] == ["造成一点伤害", "弃置一张手牌"]
    views = [item.action for item in observed[0].options]
    assert [view.kind for view in views if view is not None] == ["deal_damage", "discard_cards"]
    assert views[1] is not None
    assert views[1].get("max_count") == 1 and views[1].get("zone") == "hand"

    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert [record.context for record in decisions] == ["probe_choose_one", "probe_inner"]
    decision = decisions[0]
    assert decision.context == "probe_choose_one" and decision.source_skill == "test.choice_skill"
    assert (
        decision.selected is not None and decision.selected.handle == observed[0].options[1].handle
    )
    raw = json.loads(json.dumps(record_to_dict(decision)))
    assert raw["view"]["options"][0]["action"] == {
        "kind": "deal_damage",
        "parameters": {
            "source": 1,
            "target": 2,
            "amount": 1,
            "nature": "normal",
            "source_skill": None,
        },
    }
    assert "card" not in raw["view"]["options"][0]["action"]["parameters"]
    assert record_from_dict(raw) == decision
    assert recorder.ordered() == tuple(sorted(recorder.records, key=lambda record: record.seq))


def test_choose_one_rejects_empty_action_space_before_decision() -> None:
    runtime, _rules, recorder = build_runtime(generals=("关羽", "张飞"))
    ctx = RuleContext.wrap(runtime)
    runtime.set_alive(P2, False, reason="probe")
    recorded = len(recorder.records)
    snapshot = runtime.state.snapshot()
    with pytest.raises(RuleViolation, match="no legal action"):
        drive(
            runtime,
            ctx.choose_one(
                P1,
                "no options",
                option("伤害", ctx.damage(P1, P2, 1)),
                option("弃牌", ctx.discard_hand_cards(P1, count=1, prompt="x", reason="x")),
            ),
        )
    assert runtime.state.snapshot() == snapshot and len(recorder.records) == recorded


def _preventor_bundle() -> ContentBundle:
    skill = SkillId("test.actions.prevent")

    class Preventor(General):
        id = "test.actions.preventor"
        name = "action-preventor"
        faction = "test"
        max_health = 4

        @trigger(skill, "prevent", DamageTiming.BEFORE)
        async def prevent(self: BoundPlayer, event: DamageEditor) -> None:
            if event.proposal.target == self.id:
                event.prevent("probe prevented")

    class Other(General):
        id = "test.actions.other"
        name = "action-other"
        faction = "test"
        max_health = 4

    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.actions", version="1", generals=(Preventor, Other)
        ),
        digest="d" * 64,
    )
    return registry.resolve()


def test_available_action_may_legally_be_prevented_by_rule_context() -> None:
    def choose_damage(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        del observation, request
        assert view.kind == "options" and len(view.options) == 1
        assert view.options[0].action is not None
        assert view.options[0].action.kind == "deal_damage"
        return pick(view.options[0].handle)

    runtime, _rules, _recorder = build_runtime(
        generals=("action-other", "action-preventor"),
        bundle=_preventor_bundle(),
        policies={P1: ScriptedPolicy(choose_damage)},
    )
    ctx = RuleContext.wrap(runtime)
    outcome = drive(
        runtime,
        ctx.choose_one(P1, "damage?", option("造成伤害", DealDamage(P1, P2, 1))),
    )
    assert outcome.requested == 1 and outcome.prevented and outcome.dealt == 0
    assert runtime.state.players[P2].health == 4


def test_action_view_and_option_serialization_reject_malformed_structures() -> None:
    view = ActionView("discard_cards", (("player", 2), ("zone", "hand")))
    option_view = OptionView("d1:r:0", "弃牌", "detail", view)
    assert option_from_dict(json.loads(json.dumps(option_to_dict(option_view)))) == option_view
    with pytest.raises(ValueError, match="duplicate parameter"):
        ActionView("x", (("a", 1), ("a", 2)))
    with pytest.raises(ValueError, match="parameters must be a mapping"):
        option_from_dict(
            {"handle": "h", "label": "x", "detail": "", "action": {"kind": "x", "parameters": []}}
        )
    with pytest.raises(ValueError, match="kind"):
        ActionView("")
    with pytest.raises(TypeError, match="domain Action"):
        option("bad", cast(Any, "not-an-action"))


def test_confirm_is_plain_yes_no_decision_without_implicit_commitment() -> None:
    seen: list[tuple[list[str], str, str | None]] = []

    def decline(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        del observation
        assert request.context.reason == "probe_confirm"
        seen.append(
            (
                [item.label for item in view.options],
                request.context.reason,
                request.context.source_skill,
            )
        )
        assert request.context.invocation_id is None
        return pick(view.options[1].handle)

    runtime, _rules, recorder = build_runtime(
        generals=("关羽", "张飞"), policies={P1: ScriptedPolicy(decline)}
    )
    ctx = RuleContext.wrap(runtime)
    before = runtime.state.snapshot()
    skill = SkillId("test.only_question")
    answer = drive(
        runtime,
        ctx.confirm(
            P1,
            "你可以执行这个动作吗？",
            reason="probe_confirm",
            source_skill=skill,
            accept_label="确认执行",
            decline_label="暂不执行",
        ),
    )
    assert answer is False
    assert seen == [(["确认执行", "暂不执行"], "probe_confirm", str(skill))]
    assert runtime.state.snapshot() == before
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    assert not any(event.timing == "skill_used" for event in events)
    assert not any(
        record.context == "probe_confirm" and record.source_skill != skill
        for record in recorder.records
        if isinstance(record, DecisionRecord)
    )
    with pytest.raises(RuleViolation, match="distinguishable"):
        drive(runtime, ctx.confirm(P1, "x", accept_label="同", decline_label="同"))
    with pytest.raises(RuleViolation, match="non-empty"):
        drive(runtime, ctx.confirm(P1, " "))
    assert runtime.state.snapshot() == before


def test_draw_action_is_lazy_revalidates_recycle_and_describes_public_intent() -> None:
    runtime, _rules, recorder = build_runtime(generals=("关羽", "张飞"))
    ctx = RuleContext.wrap(runtime)
    action = ctx.draw_with_recycle(P1, 2, reason="probe draw", source_skill=SkillId("test.draw"))
    assert runtime.state.hand(P1) == () and recorder.records == []
    assert action.available()
    assert action.describe().to_dict() == {
        "kind": "draw_cards",
        "parameters": {
            "player": 1,
            "count": 2,
            "recycle_discard": True,
            "source_skill": "test.draw",
        },
    }
    drawn = drive(runtime, action)
    assert len(drawn) == 2 and runtime.state.hand(P1) == drawn
    drawn_events = [
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == "cards_drawn"
    ]
    assert len(drawn_events) == 1 and drawn_events[0].source_skill == "test.draw"
    impossible = ctx.draw_with_recycle(P1, 1000, reason="too many")
    assert impossible.available()
    snapshot = runtime.state.snapshot()
    available = len(runtime.state.cards_in(ZoneRef(ZoneKind.DECK))) + len(
        runtime.state.cards_in(ZoneRef(ZoneKind.DISCARD))
    )
    outcome = drive(runtime, impossible)
    assert outcome == GameDraw(
        reason="draw_piles_insufficient",
        requested_cards=1000,
        available_cards=available,
        purpose="too many",
    )
    assert runtime.terminal == outcome
    assert runtime.state.snapshot() == snapshot
    draw_events = [
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == "game.draw"
    ]
    assert len(draw_events) == 1 and draw_events[0].status == "completed"


def test_judge_action_is_lazy_checks_available_pile_and_publishes_typed_fact() -> None:
    runtime, _rules, recorder = build_runtime(generals=("关羽", "张飞"))
    ctx = RuleContext.wrap(runtime)
    action = ctx.judge(P2, reason="probe judge", source_skill=SkillId("test.judge"))
    assert action.available() and recorder.records == []
    assert action.describe() == ActionView("judge", (("player", 2), ("source_skill", "test.judge")))
    drawn = action.execute()
    card = drive(runtime, drawn)
    assert runtime.state.hand(P2) == () and card.id not in runtime.state.hand(P2)
    facts = [
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == "judgment"
    ]
    assert len(facts) == 1 and facts[0].source_skill == "test.judge"
    assert facts[0].payload["card"] == int(card.id) and facts[0].payload["heart"] == (
        card.suit == "heart"
    )
    runtime.set_alive(P2, False, reason="probe dead judge")
    assert not action.available()
    dead_snapshot = runtime.state.snapshot()
    with pytest.raises(RuleViolation, match="unavailable player"):
        drive(runtime, action)
    assert runtime.state.snapshot() == dead_snapshot
