"""Production tests for Zhou Yu's standard/標 反间 and hidden-hand author APIs."""

from __future__ import annotations

import json
from typing import Any

import pytest

from generals.zhou_yu import FANJIAN, ZhouYu
from sgs.contracts.action import SelectCardActionView
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord, StateRecord
from sgs.engine.randomness import SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import Card, GameState, PlayerState, SkillGrant, ZoneKind, ZoneRef
from sgs.rules.authoring import BoundPlayer, General, Skill
from sgs.rules.domain import RuleViolation
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.sdk.types import ActiveRequest
from sgs.rules.standard_military.actions import (
    UseActive,
    execute_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.basic import BasicCardRules, BasicRuleViolation
from sgs.simulation.runner import build_observation
from sgs.strategy.sdk.oracle import PolicyDecisionOracle
from sgs.trace.recorder import MemoryRecorder
from sgs.trace.serde import view_to_dict
from tests.helpers import ScriptedPolicy, drive, enter_play

P1, P2 = PlayerId(1), PlayerId(2)


def _cards() -> tuple[Card, ...]:
    return (
        Card(CardId(1), "密牌甲", "spade", 2),
        Card(CardId(2), "密牌乙", "club", 7),
        Card(CardId(3), "密牌丙", "heart", 4),
        Card(CardId(4), "密牌丁", "diamond", 9),
        Card(CardId(5), "桃", "heart", 3),
        Card(CardId(6), "闪", "diamond", 5),
        Card(CardId(7), "杀", "spade", 8),
        Card(CardId(8), "酒", "club", 10),
    )


def _book() -> RuleBook:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.zhouyu-fanjian-evidence",
            version="1",
            generals=(ZhouYu,),
        ),
        digest="a" * 64,
    )
    return RuleBook(registry.resolve())


def _runtime(
    *,
    hands: dict[int, tuple[int, ...]] | None = None,
    policies: dict[PlayerId, ScriptedPolicy] | None = None,
    grants: tuple[SkillGrant, ...] = (SkillGrant(1, FANJIAN),),
) -> tuple[GameRuntime, BasicCardRules, MemoryRecorder]:
    cards = _cards()
    by_id = {card.id: card for card in cards}
    held = set()
    for _raw_player, raw_cards in (hands or {}).items():
        for raw_card in raw_cards:
            held.add(CardId(raw_card))
            assert CardId(raw_card) in by_id
    players = tuple(
        PlayerState(player_id, f"seat-{player_id}", index, health=4, max_health=4)
        for index, player_id in enumerate((P1, P2), start=1)
    )
    state = GameState(cards, players)
    state.place_new_cards(
        tuple(card.id for card in cards if card.id not in held),
        ZoneRef(ZoneKind.DECK),
    )
    for raw_player, raw_cards in (hands or {}).items():
        state.place_new_cards(
            tuple(CardId(card) for card in raw_cards),
            ZoneRef(ZoneKind.HAND, PlayerId(raw_player)),
        )
    state.players[P1].skills.extend(grants)
    recorder = MemoryRecorder()
    selected: dict[PlayerId, Any] = {
        player.id: ScriptedPolicy(lambda *_: Selection("none")) for player in players
    }
    if policies is not None:
        selected.update(policies)
    runtime = GameRuntime(
        game_id="zhouyu-fanjian-production-test",
        rules_version="development-not-admitted",
        seed=19,
        state=state,
        scheduler=TurnScheduler(
            ("play",),
            tuple(player.id for player in players),
            lambda who: state.players[who].alive,
        ),
        triggers=_book(),
        decision_oracle=PolicyDecisionOracle(selected),
        chance_oracle=SeededChanceOracle(19),
        recorder=recorder,
        observer=build_observation,
    )
    return runtime, BasicCardRules(runtime), recorder


class _FanjianPolicy:
    def __init__(self, *, suit_label: str, card_index: int = 0, decline: bool = False) -> None:
        self.suit_label = suit_label
        self.card_index = card_index
        self.decline = decline
        self.views: list[tuple[PlayerId, str, ChoiceView]] = []

    def __call__(
        self, observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        self.views.append((observation.observer, request.context.reason, view))
        if request.context.reason == f"{FANJIAN}/target":
            if self.decline:
                return Selection("none")
            assert view.kind == "optional"
            child = view.children[0]
            assert child.kind == "subset"
            return Selection(
                "some",
                items=(Selection("list", items=(pick(child.options[0].handle),)),),
            )
        if request.context.reason == f"{FANJIAN}/suit":
            assert view.kind == "subset"
            handle = next(item.handle for item in view.options if item.label == self.suit_label)
            return Selection("list", items=(pick(handle),))
        if request.context.reason == f"{FANJIAN}/card":
            assert view.kind == "options"
            return pick(view.options[self.card_index].handle)
        raise AssertionError(f"unexpected decision {request.context.reason}")


def _fanjian_offer(rules: BasicCardRules, player: PlayerId) -> UseActive | None:
    offers = [
        action
        for action in generate_play_actions(rules, player).iter_actions()
        if isinstance(action, UseActive) and action.skill == FANJIAN
    ]
    assert len(offers) <= 1
    return offers[0] if offers else None


@pytest.mark.parametrize(
    ("chosen_suit", "expected_damage"),
    (("红桃", 1), ("梅花", 0)),
)
def test_fanjian_reveals_selected_hidden_card_then_obtains_and_conditions_damage(
    chosen_suit: str, expected_damage: int
) -> None:
    policy = _FanjianPolicy(suit_label=chosen_suit, card_index=1)
    runtime, rules, recorder = _runtime(
        hands={1: (1, 2)},
        policies={P1: ScriptedPolicy(policy), P2: ScriptedPolicy(policy)},
    )
    state = runtime.state
    enter_play(runtime, 1)
    offer = _fanjian_offer(rules, P1)
    assert offer is not None

    before_records = len(recorder.records)
    drive(runtime, execute_play_action(rules, P1, offer))

    # The policy chose the second hidden card (club), and Zhou Yu keeps the first.
    assert state.hand(P1) == (CardId(1),)
    assert state.hand(P2) == (CardId(2),)
    assert state.players[P2].health == 4 - expected_damage
    assert state.players[P2].alive
    assert state.invariant_violations() == []

    target_view = next(view for player, reason, view in policy.views if reason.endswith("/target"))
    suit_view = next(view for player, reason, view in policy.views if reason.endswith("/suit"))
    card_view = next(view for player, reason, view in policy.views if reason.endswith("/card"))
    assert target_view.kind == "optional"
    assert suit_view.kind == "subset"
    assert [item.label for item in suit_view.options] == ["黑桃", "红桃", "梅花", "方块"]
    assert card_view.kind == "options"
    assert [item.label for item in card_view.options] == ["第1张暗置手牌", "第2张暗置手牌"]
    for item in card_view.options:
        assert isinstance(item.action, SelectCardActionView)
        assert item.action.visibility == "hidden"
        assert item.action.zone == "hand"
        assert item.action.card is None
        assert item.action.intent == "reveal"
    hidden_json = json.dumps(view_to_dict(card_view), ensure_ascii=False)
    assert "密牌" not in hidden_json
    assert "密牌乙" not in hidden_json and "密牌甲" not in hidden_json
    assert "club" not in hidden_json and "spade" not in hidden_json

    records = list(recorder.ordered()[before_records:])
    decisions = [record for record in records if isinstance(record, DecisionRecord)]
    assert [(record.player, record.context) for record in decisions[:3]] == [
        (P1, f"{FANJIAN}/target"),
        (P2, f"{FANJIAN}/suit"),
        (P2, f"{FANJIAN}/card"),
    ]
    assert decisions[0].invocation_id is None
    assert all(record.source_skill == FANJIAN for record in decisions[:3])
    stages = [
        record
        for record in recorder.ordered()
        if isinstance(record, InvocationRecord) and record.skill == FANJIAN
    ]
    assert [record.status for record in stages] == ["committed", "started", "completed"]
    invocation_id = stages[0].invocation_id
    assert all(record.invocation_id == invocation_id for record in decisions[1:3])
    assert stages[0].seq < decisions[1].seq < decisions[2].seq < stages[2].seq
    assert runtime.counter(P1, 1, "used_this_phase") == 1
    assert state.usage_scopes[(P1, 1, "used_this_phase")][0] == "phase"

    events = [record for record in records if isinstance(record, EventRecord)]
    reveal = next(event for event in events if event.timing == "card_revealed")
    assert (reveal.actor, reveal.targets, reveal.source_card) == (P2, (P1,), CardId(2))
    assert reveal.source_skill == FANJIAN and reveal.invocation_id == invocation_id
    assert reveal.payload == {
        "player": int(P1),
        "card": int(CardId(2)),
        "name": "密牌乙",
        "suit": "club",
        "rank": 7,
        "reason": "反间：展示周瑜的一张手牌",
    }
    moved = next(event for event in events if event.timing == "cards_moved")
    assert moved.source_skill == FANJIAN and moved.invocation_id == invocation_id
    assert reveal.seq < moved.seq
    move_state = next(
        record
        for record in records
        if isinstance(record, StateRecord) and record.reason == "反间：获得展示的牌"
    )
    assert move_state.invocation_id == invocation_id

    damage_events = [event for event in events if event.timing.startswith("damage.")]
    if expected_damage:
        assert [str(event.timing) for event in damage_events] == [
            "damage.before",
            "damage.after",
        ]
        assert all(
            event.source_skill == FANJIAN
            and event.invocation_id == invocation_id
            and event.payload["source"] == int(P1)
            and event.payload["target"] == int(P2)
            and event.payload["amount"] == 1
            and event.payload["nature"] == "normal"
            for event in damage_events
        )
        damaged = next(
            record
            for record in records
            if isinstance(record, StateRecord) and record.reason == "受到伤害"
        )
        assert damaged.invocation_id == invocation_id
    else:
        assert damage_events == []


def test_fanjian_decline_is_not_committed_and_new_play_phase_resets_phase_limit() -> None:
    declined = _FanjianPolicy(suit_label="红桃", decline=True)
    runtime, rules, recorder = _runtime(
        hands={1: (1, 2)},
        policies={P1: ScriptedPolicy(declined), P2: ScriptedPolicy(declined)},
    )
    book = runtime.triggers
    assert isinstance(book, RuleBook)
    state = runtime.state
    enter_play(runtime, 1)
    offer = _fanjian_offer(rules, P1)
    assert offer is not None
    snapshot = state.snapshot()

    drive(runtime, execute_play_action(rules, P1, offer))

    assert state.snapshot() == snapshot
    assert runtime.counter(P1, 1, "used_this_phase") == 0
    stages = [record for record in recorder.records if isinstance(record, InvocationRecord)]
    assert [(record.skill, record.status) for record in stages] == [(FANJIAN, "declined")]
    assert not [
        record
        for record in recorder.records
        if isinstance(record, EventRecord)
        and record.timing in {"card_revealed", "cards_moved", "damage.before"}
    ]
    assert _fanjian_offer(rules, P1) is not None

    declined.decline = False
    drive(runtime, execute_play_action(rules, P1, offer))
    assert runtime.counter(P1, 1, "used_this_phase") == 1
    assert state.hand(P1) == (CardId(2),) and state.hand(P2) == (CardId(1),)
    assert _fanjian_offer(rules, P1) is None

    runtime.set_phase_context(1, P1, "play")
    assert runtime.counter(P1, 1, "used_this_phase") == 0
    assert _fanjian_offer(rules, P1) is not None
    runtime.set_phase_context(2, P1, "draw")
    requests = book.active_requests(runtime, state, P1)
    assert not [request for request in requests if request[1].id == FANJIAN]


@pytest.mark.parametrize(
    ("hands", "grants", "alive", "expected_offer"),
    [
        ({1: (1,)}, (), (True, True), False),
        ({1: ()}, (SkillGrant(1, FANJIAN),), (True, True), False),
        ({1: (1,)}, (SkillGrant(1, FANJIAN),), (True, False), False),
        ({1: (1,)}, (SkillGrant(1, FANJIAN),), (True, True), True),
    ],
)
def test_fanjian_offer_requires_grant_hand_living_target_and_play_phase(
    hands: dict[int, tuple[int, ...]],
    grants: tuple[SkillGrant, ...],
    alive: tuple[bool, bool],
    expected_offer: bool,
) -> None:
    runtime, rules, _recorder = _runtime(hands=hands, grants=grants)
    book = runtime.triggers
    assert isinstance(book, RuleBook)
    runtime.state.players[P1].alive = alive[0]
    runtime.state.players[P2].alive = alive[1]
    enter_play(runtime, 1)
    offer = _fanjian_offer(rules, P1)
    assert (offer is not None) is expected_offer
    if expected_offer:
        runtime.set_phase_context(1, P1, "discard")
        requests = book.active_requests(runtime, runtime.state, P1)
        assert not [request for request in requests if request[1].id == FANJIAN]


def test_fanjian_stale_offer_is_rejected_before_decision_or_commit() -> None:
    runtime, rules, recorder = _runtime(hands={1: (1,)})
    state = runtime.state
    enter_play(runtime, 1)
    offer = _fanjian_offer(rules, P1)
    assert offer is not None
    state.move_cards((CardId(1),), ZoneRef(ZoneKind.DISCARD))
    before = len(recorder.records)

    with pytest.raises(BasicRuleViolation, match=r"no longer legal|RuleViolation"):
        drive(runtime, execute_play_action(rules, P1, offer))

    assert len(recorder.records) == before
    assert runtime.counter(P1, 1, "used_this_phase") == 0


def test_hidden_hand_author_api_rejects_own_hand_and_stale_transfer() -> None:
    self_skill_id = SkillId("test.hidden-hand.self")
    stale_skill_id = SkillId("test.hidden-hand.stale")
    self_skill = Skill("暗手自选探针", id=self_skill_id)
    stale_skill = Skill("暗手失效探针", id=stale_skill_id)

    class HiddenProbe(General):
        id = "test.hidden-hand.general"
        name = "hidden-probe"
        faction = "test"
        max_health = 4

        self_declaration = self_skill
        stale_declaration = stale_skill

        @self_skill.active(
            offer="探针：选择自己的暗手",
            when=lambda self: self.is_play_phase(),
            limit=None,
        )
        async def choose_own(self: BoundPlayer) -> None:
            await self.select_hidden_hand_card(self, prompt="非法自选手牌")

        @stale_skill.active(
            offer="探针：移动已失效的牌",
            when=lambda self: self.is_play_phase(),
            limit=None,
        )
        async def stale(self: BoundPlayer) -> None:
            await self.obtain_hand_card(CardId(1), from_player=self.player(P2))

    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.hidden-hand", version="1", generals=(HiddenProbe,)
        ),
        digest="e" * 64,
    )
    cards = _cards()
    state = GameState(
        cards,
        (
            PlayerState(P1, "probe", 1, health=4, max_health=4),
            PlayerState(P2, "holder", 2, health=4, max_health=4),
        ),
    )
    state.place_new_cards(tuple(card.id for card in cards[2:]), ZoneRef(ZoneKind.DECK))
    state.place_new_cards((CardId(1),), ZoneRef(ZoneKind.HAND, P1))
    state.place_new_cards((CardId(2),), ZoneRef(ZoneKind.HAND, P2))
    state.players[P1].skills.extend((SkillGrant(1, self_skill_id), SkillGrant(2, stale_skill_id)))
    recorder = MemoryRecorder()
    runtime = GameRuntime(
        game_id="hidden-hand-api-guards",
        rules_version="development-not-admitted",
        seed=1,
        state=state,
        scheduler=TurnScheduler(("play",), (P1, P2), lambda who: state.players[who].alive),
        triggers=RuleBook(registry.resolve()),
        decision_oracle=PolicyDecisionOracle({P1: ScriptedPolicy(lambda *_: pick("none"))}),
        chance_oracle=SeededChanceOracle(1),
        recorder=recorder,
        observer=build_observation,
    )
    runtime.set_phase_context(1, P1, "play")
    book = runtime.triggers
    assert isinstance(book, RuleBook)
    self_definition = book.definition(self_skill_id)
    stale_definition = book.definition(stale_skill_id)
    assert self_definition.active is not None and stale_definition.active is not None

    with pytest.raises(RuleViolation, match="another player's hand"):
        drive(
            runtime,
            self_definition.active.execute(
                runtime, P1, 1, ActiveRequest("choose_own", "choose own")
            ),
        )
    with pytest.raises(RuleViolation, match="no longer in the source player's hand"):
        drive(
            runtime,
            stale_definition.active.execute(runtime, P1, 2, ActiveRequest("stale", "stale")),
        )
    assert state.hand(P1) == (CardId(1),)
    assert state.hand(P2) == (CardId(2),)
    assert [
        record.status for record in recorder.records if isinstance(record, InvocationRecord)
    ] == ["committed", "started", "failed", "committed", "started", "failed"]
