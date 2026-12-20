from __future__ import annotations

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import Card, Suit, ZoneKind, ZoneRef
from sgs.rules.fixture.cards import card_from_spec
from sgs.rules.fixture.constants import (
    EVADE,
    GANGLIE,
    INSIGHT,
    MEND,
    PAOXIAO,
    STRIKE,
    STRIKE_COUNT,
    UNLIMITED_STRIKES,
    WUSHENG,
    ZHIHENG,
)
from sgs.rules.fixture.errors import FixtureRuleError
from sgs.rules.fixture.rules import (
    PlayCard,
    UseActive,
    execute_action,
    generate_actions,
    reset_turn_state,
    strike_limit,
)
from sgs.rules.sdk.registry import RuleBook
from sgs.rules.sdk.types import ONCE_PER_PHASE_COUNTER
from sgs.strategy.policies import DemoPolicy
from tests.helpers import ScriptedPolicy, build_runtime, drive, enter_play

P1 = PlayerId(1)
P2 = PlayerId(2)
DISCARD = ZoneRef(ZoneKind.DISCARD)


def card(card_id: int, name: str, suit: Suit, rank: int) -> Card:
    return card_from_spec(card_id, name, suit, rank)


def accept_activation(choice: ChoiceView) -> Selection:
    assert choice.kind == "options" and [option.label for option in choice.options] == [
        "发动【刚烈】",
        "不发动",
    ]
    return pick(choice.options[0].handle)


def reject_activation(choice: ChoiceView) -> Selection:
    return pick(choice.options[1].handle)


def option_named(view: ChoiceView, text: str) -> str:
    for option in view.options:
        if text in option.label:
            return option.handle
    raise AssertionError(
        f"no option contains {text!r}: {[option.label for option in view.options]}"
    )


# -- 武圣 -----------------------------------------------------------------


def test_wusheng_treats_red_non_slash_cards_as_slash_and_keeps_material_provenance() -> None:
    cards = (
        card(1, EVADE, "heart", 2),
        card(2, MEND, "heart", 3),
        card(3, STRIKE, "spade", 7),
        card(4, STRIKE, "heart", 10),
        card(5, INSIGHT, "heart", 7),
        card(6, EVADE, "diamond", 2),
    )
    runtime, rules, recorder = build_runtime(
        generals=("关羽", "张飞"), cards=cards, hands={1: (1, 2, 3, 4, 5)}
    )
    state = runtime.state
    enter_play(runtime, 1)

    proposed = rules.virtual_cards(state, P1, "play")
    assert [virtual.materials for virtual in proposed] == [(1,), (2,), (5,)]
    assert all(virtual.name == STRIKE and virtual.source_skill == WUSHENG for virtual in proposed)
    option_list = generate_actions(runtime, rules, P1)
    labels = [option.label for option in option_list]
    assert any(label.startswith("武圣：将「闪」♥2当【杀】使用") for label in labels)
    assert not any("「杀」♠7当" in label or "「杀」♥10当" in label for label in labels)

    chosen = next(
        option.value for option in option_list if option.label.startswith("武圣：将「闪」♥2")
    )
    assert isinstance(chosen, PlayCard)
    drive(runtime, execute_action(runtime, rules, P1, chosen))

    assert state.cards_in(DISCARD) == (1,)
    assert state.players[P2].health == 3
    assert runtime.counter(P1, 0, STRIKE_COUNT) == 1
    used = next(
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == "card_used"
    )
    assert used.source_skill == WUSHENG
    assert used.source_card is None
    assert used.payload == {"name": STRIKE, "materials": [1], "targets": [2], "virtual": True}

    # 武圣 is also a response ability outside the owner's turn; use="play" is not.
    runtime.set_phase_context(2, P2, "play")
    assert {virtual.materials for virtual in rules.virtual_cards(state, P1, "play")} == set()
    responses = rules.virtual_cards(state, P1, "respond")
    assert {virtual.materials for virtual in responses} == {(2,), (5,)}
    assert all(virtual.use == "respond" for virtual in responses)


# -- 咆哮 -----------------------------------------------------------------


def test_paoxiao_allows_repeated_slashes_and_losing_the_skill_removes_that_modifier() -> None:
    cards = (
        card(1, STRIKE, "spade", 7),
        card(2, STRIKE, "club", 2),
        card(3, STRIKE, "spade", 8),
        card(4, MEND, "heart", 3),
        card(5, EVADE, "heart", 2),
    )
    runtime, rules, recorder = build_runtime(
        generals=("张飞", "关羽"), cards=cards, hands={1: (1, 2, 3)}, seed=3
    )
    del recorder
    state = runtime.state
    enter_play(runtime, 1)

    assert strike_limit(rules, runtime, P1) == UNLIMITED_STRIKES
    assert strike_limit(rules, runtime, P2) == 1

    def slash_options() -> list[PlayCard]:
        return [
            option.value
            for option in generate_actions(runtime, rules, P1)
            if isinstance(option.value, PlayCard) and option.value.name == STRIKE
        ]

    first, second, _third = slash_options()
    drive(runtime, execute_action(runtime, rules, P1, first))
    assert runtime.counter(P1, 0, STRIKE_COUNT) == 1
    assert state.players[P2].health == 3
    drive(runtime, execute_action(runtime, rules, P1, second))
    assert runtime.counter(P1, 0, STRIKE_COUNT) == 2
    assert state.players[P2].health == 2
    assert len(slash_options()) == 1

    paoxiao_instance = next(
        grant.instance for grant in state.players[P1].skills if grant.skill == PAOXIAO
    )
    runtime.revoke_skill(P1, paoxiao_instance, reason="test: lose 咆哮")
    assert strike_limit(rules, runtime, P1) == 1
    reset_turn_state(runtime, rules, P1)
    third = slash_options()[0]
    drive(runtime, execute_action(runtime, rules, P1, third))
    assert runtime.counter(P1, 0, STRIKE_COUNT) == 1
    assert slash_options() == []
    assert state.players[P2].health == 1


# -- 制衡 -----------------------------------------------------------------


def test_zhiheng_once_per_phase_discards_any_chosen_subset_then_draws_the_same_count() -> None:
    cards = (
        card(1, STRIKE, "spade", 7),
        card(2, EVADE, "heart", 2),
        card(3, MEND, "heart", 3),
        card(4, STRIKE, "club", 2),
        card(5, INSIGHT, "heart", 7),
        card(6, EVADE, "diamond", 2),
        card(7, MEND, "heart", 4),
    )
    chosen_labels = ["「杀」♠7", "「桃」♥3"]

    def sun_quan(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        del observation
        if request.context.reason == "standard.zhiheng/discard":
            handles = tuple(pick(option_named(view, text)) for text in chosen_labels)
            return Selection("list", items=handles)
        raise AssertionError(f"unexpected decision {request.context.reason}")

    policy = ScriptedPolicy(sun_quan)
    runtime, rules, recorder = build_runtime(
        generals=("孙权", "夏侯惇"),
        cards=cards,
        hands={1: (1, 2, 3)},
        policies={P1: policy, P2: DemoPolicy(2)},
    )
    state = runtime.state
    enter_play(runtime, 1)

    offers = [
        option.value
        for option in generate_actions(runtime, rules, P1)
        if isinstance(option.value, UseActive) and option.value.skill == ZHIHENG
    ]
    assert len(offers) == 1
    offer = offers[0]
    drive(runtime, execute_action(runtime, rules, P1, offer))

    assert state.cards_in(DISCARD) == (1, 3)
    assert state.hand(P1) == (2, 4, 5)
    instance = offer.instance
    assert runtime.counter(P1, instance, ONCE_PER_PHASE_COUNTER) == 1
    assert not [
        option
        for option in generate_actions(runtime, rules, P1)
        if isinstance(option.value, UseActive) and option.value.skill == ZHIHENG
    ]
    stages = [record for record in recorder.records if isinstance(record, InvocationRecord)]
    assert [record.status for record in stages] == ["committed", "started", "completed"]
    assert len({record.invocation_id for record in stages}) == 1
    invocation_id = stages[0].invocation_id
    drawn = next(
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == "cards_drawn"
    )
    assert drawn.source_skill == ZHIHENG and drawn.invocation_id == invocation_id
    assert drawn.payload["count"] == 2

    before = state.snapshot()
    with pytest.raises(FixtureRuleError, match="no longer legal"):
        drive(runtime, execute_action(runtime, rules, P1, offer))
    assert state.snapshot() == before

    runtime.set_phase_context(1, P1, "play")
    assert runtime.counter(P1, instance, ONCE_PER_PHASE_COUNTER) == 0
    assert [
        option
        for option in generate_actions(runtime, rules, P1)
        if isinstance(option.value, UseActive) and option.value.skill == ZHIHENG
    ]
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert [record.context for record in decisions] == ["standard.zhiheng/discard"]
    assert isinstance(decisions[0].selected, Selection)
    assert decisions[0].selected.kind == "list" and len(decisions[0].selected.items) == 2


# -- 刚烈 -----------------------------------------------------------------


def attack_cards(judgment_suit: str = "club", *, rich_attacker: bool = True) -> tuple[Card, ...]:
    if judgment_suit == "heart":
        judgment = card(4, MEND, "heart", 4)
    elif judgment_suit == "club":
        judgment = card(4, STRIKE, "club", 2)
    else:
        judgment = card(4, STRIKE, "spade", 8)
    tail = (
        card(5, EVADE, "heart", 2),
        card(6, INSIGHT, "heart", 7),
    )
    if rich_attacker:
        return (
            card(1, STRIKE, "spade", 7),
            card(2, MEND, "heart", 3),
            card(3, EVADE, "diamond", 2),
            judgment,
            *tail,
        )
    return (card(1, STRIKE, "spade", 7), judgment, *tail)


def first_slash(runtime: GameRuntime, rules: RuleBook) -> PlayCard:
    options = generate_actions(runtime, rules, P1)
    for option in options:
        if isinstance(option.value, PlayCard) and option.value.name == STRIKE:
            return option.value
    raise AssertionError("no 杀 was offered")


def test_ganglie_non_heart_lets_damage_source_choose_to_discard_two_cards() -> None:
    cards = attack_cards("club", rich_attacker=True)

    def zhang_fei(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        del observation
        if request.context.reason == "standard.ganglie/choose_one":
            return pick(option_named(view, "弃置两张手牌"))
        if request.context.reason == "standard.ganglie/discard":
            assert view.kind == "subset" and (view.minimum, view.maximum) == (2, 2)
            return Selection("list", items=tuple(pick(option.handle) for option in view.options))
        raise AssertionError(f"unexpected decision {request.context.reason}")

    def xiahou_dun(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        del observation
        if request.context.reason == "standard.ganglie/activate":
            return accept_activation(view)
        raise AssertionError(f"unexpected decision {request.context.reason}")

    runtime, rules, recorder = build_runtime(
        generals=("张飞", "夏侯惇"),
        cards=cards,
        hands={1: (1, 2, 3)},
        policies={P1: ScriptedPolicy(zhang_fei), P2: ScriptedPolicy(xiahou_dun)},
    )
    state = runtime.state
    enter_play(runtime, 1)
    drive(runtime, execute_action(runtime, rules, P1, first_slash(runtime, rules)))

    assert state.players[P2].health == 3
    assert state.players[P1].health == 4
    assert state.hand(P1) == ()
    assert state.cards_in(DISCARD) == (4, 2, 3, 1)
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert [(int(record.player), record.context) for record in decisions] == [
        (2, "standard.ganglie/activate"),
        (1, "standard.ganglie/choose_one"),
        (1, "standard.ganglie/discard"),
    ]
    assert all(record.source_skill == GANGLIE for record in decisions)
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    judgment = next(event for event in events if event.timing == "judgment")
    outer_damage = next(event for event in events if event.timing == "damage.after")
    assert judgment.parent == outer_damage.id
    assert judgment.payload["suit"] == "club" and judgment.payload["heart"] is False
    assert [event.timing for event in events].count("damage.before") == 1
    invocations = [r for r in recorder.ordered() if isinstance(r, InvocationRecord)]
    assert [(r.status, r.owner, r.skill) for r in invocations] == [
        ("opportunity", P2, GANGLIE),
        ("started", P2, GANGLIE),
        ("committed", P2, GANGLIE),
        ("completed", P2, GANGLIE),
    ]
    opportunity, started, committed, completed = invocations
    activation = decisions[0]
    assert activation.context == "standard.ganglie/activate"
    assert opportunity.event_id == started.event_id == committed.event_id == outer_damage.id
    assert len({r.invocation_id for r in invocations}) == 1
    assert activation.invocation_id == opportunity.invocation_id
    assert opportunity.seq < started.seq < activation.seq < committed.seq < completed.seq


def test_ganglie_damage_option_deals_nested_damage_from_xiahou_dun() -> None:
    cards = attack_cards("club", rich_attacker=True)

    def zhang_fei(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        del observation
        if request.context.reason == "standard.ganglie/choose_one":
            return pick(option_named(view, "受到"))
        raise AssertionError(f"unexpected decision {request.context.reason}")

    def xiahou_dun(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        del observation
        if request.context.reason == "standard.ganglie/activate":
            return accept_activation(view)
        raise AssertionError(f"unexpected decision {request.context.reason}")

    runtime, rules, recorder = build_runtime(
        generals=("张飞", "夏侯惇"),
        cards=cards,
        hands={1: (1, 2, 3)},
        policies={P1: ScriptedPolicy(zhang_fei), P2: ScriptedPolicy(xiahou_dun)},
    )
    state = runtime.state
    enter_play(runtime, 1)
    drive(runtime, execute_action(runtime, rules, P1, first_slash(runtime, rules)))

    assert state.players[P2].health == 3
    assert state.players[P1].health == 3
    assert state.hand(P1) == (2, 3)
    events = [record for record in recorder.ordered() if isinstance(record, EventRecord)]
    after_events = [event for event in events if event.timing == "damage.after"]
    assert len(after_events) == 2
    outer, inner = after_events
    assert outer.payload["target"] == 2 and outer.payload["amount"] == 1
    assert inner.payload["target"] == 1 and inner.payload["amount"] == 1
    assert inner.source_skill == GANGLIE and inner.actor == P2
    inner_before = next(
        event
        for event in events
        if event.timing == "damage.before" and event.source_skill == GANGLIE
    )
    assert inner_before.parent == outer.id
    assert inner.parent == inner_before.id
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert [record.context for record in decisions] == [
        "standard.ganglie/activate",
        "standard.ganglie/choose_one",
    ]
    choice_record = decisions[1]
    assert choice_record.source_skill == GANGLIE
    offered = [(item.label, item.action) for item in choice_record.view.options]
    assert [label for label, _view in offered] == ["弃置两张手牌", "受到夏侯惇造成的1点伤害"]
    views = [view for _label, view in offered if view is not None]
    assert [(view.kind, view.get("source_skill")) for view in views] == [
        ("discard_cards", str(GANGLIE)),
        ("deal_damage", str(GANGLIE)),
    ]
    assert views[0].get("min_count") == 2 and views[0].get("max_count") == 2
    assert views[1].get("amount") == 1 and views[1].get("target") == 1
    # The nested damage targets the attacker, not the Ganglie owner. It must
    # not allocate a second opportunity/invocation for the same skill owner.
    invocations = [r for r in recorder.ordered() if isinstance(r, InvocationRecord)]
    assert [(r.status, r.owner, r.skill) for r in invocations] == [
        ("opportunity", P2, GANGLIE),
        ("started", P2, GANGLIE),
        ("committed", P2, GANGLIE),
        ("completed", P2, GANGLIE),
    ]
    assert invocations[0].event_id == outer.id
    assert all(r.parent is None for r in invocations)


def test_ganglie_heart_judgment_ends_effect_without_asking_damage_source() -> None:
    cards = attack_cards("heart")

    def xiahou_dun(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        del observation
        assert request.context.reason == "standard.ganglie/activate"
        return accept_activation(view)

    runtime, rules, recorder = build_runtime(
        generals=("张飞", "夏侯惇"),
        cards=cards,
        hands={1: (1, 2, 3)},
        policies={P1: DemoPolicy(1), P2: ScriptedPolicy(xiahou_dun)},
    )
    state = runtime.state
    enter_play(runtime, 1)
    drive(runtime, execute_action(runtime, rules, P1, first_slash(runtime, rules)))

    assert state.players[P2].health == 3 and state.players[P1].health == 4
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert [record.context for record in decisions] == ["standard.ganglie/activate"]
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    judgment = next(event for event in events if event.timing == "judgment")
    assert judgment.payload["heart"] is True
    assert state.cards_in(DISCARD) == (4, 1)


def test_ganglie_can_be_declined_and_without_two_cards_only_damage_is_automatic() -> None:
    cards = attack_cards("club", rich_attacker=True)

    def decline(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        del observation, request
        return reject_activation(view)

    runtime, rules, recorder = build_runtime(
        generals=("张飞", "夏侯惇"),
        cards=cards,
        hands={1: (1, 2, 3)},
        policies={P1: DemoPolicy(1), P2: ScriptedPolicy(decline)},
    )
    state = runtime.state
    enter_play(runtime, 1)
    drive(runtime, execute_action(runtime, rules, P1, first_slash(runtime, rules)))
    assert state.players[P2].health == 3 and state.hand(P1) == (2, 3)
    assert not any(isinstance(r, EventRecord) and r.timing == "judgment" for r in recorder.records)
    declined_decisions = [r for r in recorder.records if isinstance(r, DecisionRecord)]
    assert [r.context for r in declined_decisions] == ["standard.ganglie/activate"]
    assert state.cards_in(DISCARD) == (1,)
    declined_stages = [r for r in recorder.ordered() if isinstance(r, InvocationRecord)]
    assert [(r.status, r.owner, r.skill) for r in declined_stages] == [
        ("opportunity", P2, GANGLIE),
        ("started", P2, GANGLIE),
        ("declined", P2, GANGLIE),
        ("completed", P2, GANGLIE),
    ]
    declined_opportunity, declined_started, declined, declined_completed = declined_stages
    assert len({r.invocation_id for r in declined_stages}) == 1
    assert declined_decisions[0].invocation_id == declined.invocation_id
    assert (
        declined_opportunity.seq
        < declined_started.seq
        < declined_decisions[0].seq
        < declined.seq
        < declined_completed.seq
    )

    cards2 = attack_cards("club", rich_attacker=False)

    def accept(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        del observation, request
        return accept_activation(view)

    runtime2, rules2, recorder2 = build_runtime(
        generals=("张飞", "夏侯惇"),
        cards=cards2,
        hands={1: (1,)},
        policies={P1: DemoPolicy(1), P2: ScriptedPolicy(accept)},
    )
    enter_play(runtime2, 1)
    drive(runtime2, execute_action(runtime2, rules2, P1, first_slash(runtime2, rules2)))
    assert runtime2.state.players[P2].health == 3
    assert runtime2.state.players[P1].health == 3
    accepted_decisions = [r for r in recorder2.records if isinstance(r, DecisionRecord)]
    assert [r.context for r in accepted_decisions] == ["standard.ganglie/activate"]
    accepted_stages = [r for r in recorder2.ordered() if isinstance(r, InvocationRecord)]
    assert [(r.status, r.owner, r.skill) for r in accepted_stages] == [
        ("opportunity", P2, GANGLIE),
        ("started", P2, GANGLIE),
        ("committed", P2, GANGLIE),
        ("completed", P2, GANGLIE),
    ]
    accepted_opportunity, accepted_started, accepted, accepted_completed = accepted_stages
    assert len({r.invocation_id for r in accepted_stages}) == 1
    assert accepted_decisions[0].invocation_id == accepted.invocation_id
    assert (
        accepted_opportunity.seq
        < accepted_started.seq
        < accepted_decisions[0].seq
        < accepted.seq
        < accepted_completed.seq
    )


def test_dead_xiahou_dun_cannot_activate_ganglie_after_lethal_damage() -> None:
    cards = (
        card(1, STRIKE, "spade", 7),
        card(2, EVADE, "diamond", 2),
        card(3, STRIKE, "club", 3),
        card(4, STRIKE, "club", 2),
    )
    runtime, rules, recorder = build_runtime(
        generals=("张飞", "夏侯惇"), cards=cards, hands={1: (1, 2, 3)}
    )
    state = runtime.state
    runtime.change_health(P2, -3, reason="test: set lethal range")
    enter_play(runtime, 1)
    drive(runtime, execute_action(runtime, rules, P1, first_slash(runtime, rules)))
    assert not state.players[P2].alive
    assert state.hand(P2) == ()
    assert not any(isinstance(r, DecisionRecord) for r in recorder.records)
    assert not any(isinstance(r, EventRecord) and r.timing == "judgment" for r in recorder.records)
    death = next(r for r in recorder.records if isinstance(r, EventRecord) and r.timing == "death")
    assert death.targets == (P2,)
    # The grader owner was dead when the after-window opened, so no chance
    # was allocated for the handler to decline internally.
    assert not any(isinstance(r, InvocationRecord) for r in recorder.records)
