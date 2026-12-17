from __future__ import annotations

from generals.huang_gai import KUROU
from sgs.contracts.ids import PlayerId
from sgs.contracts.trace import EventRecord, StateRecord
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import Card
from sgs.rules.fixture.cards import fixture_deck
from sgs.rules.fixture.rules import UseActive, execute_action, generate_actions
from sgs.rules.sdk.registry import RuleBook
from tests.helpers import build_runtime, drive, enter_play

P1 = PlayerId(1)


def kurou_offer(runtime: GameRuntime, rules: RuleBook) -> UseActive:
    for option in generate_actions(runtime, rules, P1):
        action = option.value
        if isinstance(action, UseActive) and action.skill == KUROU:
            return action
    raise AssertionError("苦肉 offer is missing")


def test_kurou_is_repeatable_loses_health_not_damage_and_draws_two() -> None:
    runtime, rules, recorder = build_runtime(generals=("黄盖", "张飞"))
    enter_play(runtime, 1)
    offer = kurou_offer(runtime, rules)
    assert offer.offer.label == "苦肉：失去1点体力，然后摸两张牌"
    drive(runtime, execute_action(runtime, rules, P1, offer))
    assert runtime.player(P1).health == 3 and len(runtime.state.hand(P1)) == 2
    # No per-turn counter: the same skill can be activated again in this play phase.
    drive(runtime, execute_action(runtime, rules, P1, offer))
    assert runtime.player(P1).health == 2 and len(runtime.state.hand(P1)) == 4
    events = [record for record in recorder.ordered() if isinstance(record, EventRecord)]
    assert not any(event.timing in {"damage.before", "damage.after"} for event in events)
    uses = [event for event in events if event.timing == "skill_used"]
    assert len(uses) == 2 and all(event.source_skill == KUROU for event in uses)
    assert [event.payload["health"] for event in uses] == [3, 2]
    draws = [event for event in events if event.timing == "cards_drawn"]
    assert len(draws) == 2 and all(event.source_skill == KUROU for event in draws)
    state = [
        record
        for record in recorder.ordered()
        if isinstance(record, StateRecord) and record.reason == "苦肉：失去1点体力"
    ]
    assert len(state) == 2 and all(record.invocation_id is not None for record in state)
    # Outside the owner's play phase the offer disappears without touching state.
    runtime.set_phase_context(1, P1, "discard")
    assert not any(
        definition.id == KUROU
        for _instance, definition, _offer in rules.active_requests(runtime, runtime.state, P1)
    )


def test_kurou_death_enters_dying_and_does_not_draw() -> None:
    runtime, rules, recorder = build_runtime(generals=("黄盖", "张飞"))
    enter_play(runtime, 1)
    runtime.change_health(P1, -3, reason="test: lethal setup")
    offer = kurou_offer(runtime, rules)
    drive(runtime, execute_action(runtime, rules, P1, offer))
    assert runtime.player(P1).health == 0 and not runtime.player(P1).alive
    assert runtime.state.hand(P1) == ()
    events = [record for record in recorder.ordered() if isinstance(record, EventRecord)]
    assert any(event.timing == "dying.enter" for event in events)
    assert any(event.timing == "death" and event.targets == (P1,) for event in events)
    assert not any(event.timing == "cards_drawn" for event in events)
    used = next(event for event in events if event.timing == "skill_used")
    assert used.source_skill == KUROU and used.payload["alive"] is False


def test_kurou_rescued_from_dying_continues_to_draw_two() -> None:
    deck: tuple[Card, ...] = fixture_deck()
    peach = next(card for card in deck if card.name == "桃")
    runtime, rules, recorder = build_runtime(
        generals=("黄盖", "张飞"), cards=deck, hands={1: (int(peach.id),)}
    )
    enter_play(runtime, 1)
    runtime.change_health(P1, -3, reason="test: dying setup")
    offer = kurou_offer(runtime, rules)
    drive(runtime, execute_action(runtime, rules, P1, offer))
    assert runtime.player(P1).health == 1 and runtime.player(P1).alive
    assert runtime.state.hand(P1) != () and peach.id not in runtime.state.hand(P1)
    # Two cards drawn after rescue, in addition to the consumed rescue 桃.
    assert len(runtime.state.hand(P1)) == 2
    events = [record for record in recorder.ordered() if isinstance(record, EventRecord)]
    assert any(event.timing == "dying.enter" for event in events)
    assert any(event.timing == "cards_drawn" for event in events)
    assert not any(event.timing == "death" for event in events)
